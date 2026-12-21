import asyncio
import hashlib
import hmac
import json
import logging
import os
from pathlib import Path
from typing import Literal
import secrets
import sqlite3
import time
import uuid
from contextlib import asynccontextmanager, contextmanager

import httpx
from fastapi import FastAPI, Request, HTTPException, UploadFile, File, Depends, Header
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from . import accounts
from .score import extract_docx, parse_text, validate_score, midi_bytes, preview_wav

ROOT = Path(os.environ.get('MUSIC_DATA', Path(__file__).resolve().parents[1] / 'runtime')).resolve()
ROOT.mkdir(parents=True, exist_ok=True)
(ROOT / 'assets').mkdir(exist_ok=True)
ACE = os.environ.get('ACE_URL', 'http://127.0.0.1:18011').rstrip('/')
LOG = logging.getLogger('music')

@contextmanager
def db():
    con=sqlite3.connect(ROOT/'music.db', timeout=30)
    con.row_factory=sqlite3.Row
    con.execute('PRAGMA foreign_keys=ON')
    try:
        yield con
        con.commit()
    except BaseException:
        con.rollback(); raise
    finally:
        con.close()

def identifier(): return str(uuid.uuid4())
def dump(value): return json.dumps(value, ensure_ascii=False, separators=(',', ':'))

def initialize():
    with db() as con:
        con.execute('PRAGMA journal_mode=WAL')
        con.executescript('''
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,expires REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY,name TEXT NOT NULL,created REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS deleted_projects(project_id TEXT PRIMARY KEY REFERENCES projects(id),deleted REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS versions(id TEXT PRIMARY KEY,project_id TEXT REFERENCES projects(id),content TEXT NOT NULL,confirmed INTEGER NOT NULL,created REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS assets(id TEXT PRIMARY KEY,project_id TEXT REFERENCES projects(id),name TEXT NOT NULL,path TEXT NOT NULL,kind TEXT NOT NULL,created REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,project_id TEXT REFERENCES projects(id),type TEXT NOT NULL,state TEXT NOT NULL,stage TEXT NOT NULL,input TEXT NOT NULL,upstream_id TEXT,asset_id TEXT,error TEXT,created REAL NOT NULL,updated REAL NOT NULL,cancel INTEGER DEFAULT 0,idem TEXT UNIQUE);
        CREATE INDEX IF NOT EXISTS job_queue ON jobs(state,created);
        CREATE TABLE IF NOT EXISTS job_assets(job_id TEXT REFERENCES jobs(id),asset_id TEXT REFERENCES assets(id),role TEXT NOT NULL,PRIMARY KEY(job_id,role));
        CREATE TABLE IF NOT EXISTS asset_derivatives(source_id TEXT REFERENCES assets(id),format TEXT NOT NULL,asset_id TEXT REFERENCES assets(id),PRIMARY KEY(source_id,format));
        CREATE TABLE IF NOT EXISTS deleted_jobs(job_id TEXT PRIMARY KEY REFERENCES jobs(id),deleted REAL NOT NULL);
        ''')
        if 'submission_started' not in [row['name'] for row in con.execute('PRAGMA table_info(jobs)')]:
            con.execute('ALTER TABLE jobs ADD COLUMN submission_started INTEGER DEFAULT 0')
        if not con.execute("SELECT 1 FROM settings WHERE key='password'").fetchone():
            password=os.environ.get('MUSIC_ADMIN_PASSWORD') or secrets.token_urlsafe(14)
            salt=secrets.token_hex(16)
            digest=hashlib.pbkdf2_hmac('sha256',password.encode(),salt.encode(),300000).hex()
            con.execute('INSERT INTO settings VALUES (?,?)',('password',salt+':'+digest))
            access=ROOT/'initial-admin-password.txt'; access.write_text(password,encoding='utf-8'); access.chmod(0o600)
        accounts.initialize(con)
        con.execute("UPDATE jobs SET state='failed',stage='提交状态需要核对',error='服务在提交模型任务时中断，请核对上游日志再重试' WHERE state='running' AND submission_started=1 AND upstream_id IS NULL")
        con.execute("UPDATE jobs SET state='queued',stage='服务重启后恢复',updated=? WHERE state='running'", (time.time(),))
    from . import asset_center
    asset_center.initialize(db)
    from . import digital_human
    digital_human.initialize(db)

async def require_session(request: Request):
    token=request.cookies.get('music_session','')
    with db() as con:
        row=con.execute('SELECT s.expires,u.id,u.username,u.role FROM sessions s JOIN session_users su ON su.token=s.token JOIN users u ON u.id=su.user_id WHERE s.token=?',(hashlib.sha256(token.encode()).hexdigest(),)).fetchone()
    if not row or row['expires'] < time.time(): raise HTTPException(401,'请登录')
    if request.method not in ('GET','HEAD','OPTIONS'):
        from urllib.parse import urlsplit
        origin=request.headers.get('origin')
        if origin and urlsplit(origin).netloc != request.headers.get('host'):
            raise HTTPException(403,'请求来源不匹配')
        if request.headers.get('x-music-client') != 'web': raise HTTPException(403,'缺少请求校验头')
    marker=accounts.current_user.set({'id':row['id'],'username':row['username'],'role':row['role']})
    try:yield accounts.current_user.get()
    finally:accounts.current_user.reset(marker)

def project_exists(project_id):
    with db() as con:
        accounts.authorize(con,project_id)

def asset_record(project_id, path, name, kind):
    aid=identifier()
    with db() as con:
        con.execute('INSERT INTO assets VALUES (?,?,?,?,?,?)',(aid,project_id,name,str(path),kind,time.time()))
    return aid

def update_job(jid, **values):
    values['updated']=time.time()
    with db() as con:
        con.execute('UPDATE jobs SET '+','.join(f'{key}=?' for key in values)+' WHERE id=?',(*values.values(),jid))

async def execute_job(job):
    jid=job['id']; data=json.loads(job['input'])
    if job['type']=='generate_yue2':
        from .yue2_backend import execute
        await execute(job)
        return
    output=ROOT/'assets'/f'{jid}.wav'
    if job['cancel'] and not job['upstream_id']:
        update_job(jid,state='canceled',stage='已取消')
        return
    if job['type']=='preview':
        update_job(jid,stage='渲染曲谱旋律')
        await asyncio.to_thread(preview_wav,data['score'],output)
    elif job['type']=='generate_song':
        async with httpx.AsyncClient(timeout=60,trust_env=False) as client:
            upstream=job['upstream_id']
            if not upstream:
                update_job(jid,stage='提交 GPU 生成任务')
                parameters={
                    'prompt':data['prompt'],'lyrics':data['lyrics'],'bpm':data['bpm'],
                    'key_scale':data['key'],'time_signature':'4','audio_duration':data['duration'],
                    'vocal_language':'zh','audio_format':'wav','batch_size':1,'thinking':False,
                    'use_cot_caption':False,'use_cot_language':False,'inference_steps':8,
                    'use_random_seed':False,'seed':data['seed'],'task_type':'text2music'}
                if data.get('reference_asset_id'):
                    with db() as con:
                        source=con.execute('SELECT path FROM assets WHERE id=? AND project_id=?',(data['reference_asset_id'],job['project_id'])).fetchone()
                    if not source: raise ValueError('参考音频不存在')
                    parameters.update(task_type='cover',audio_cover_strength=data['cover_strength'])
                # A transport timeout here is ambiguous. Do not automatically submit again.
                update_job(jid,stage='正在提交，请勿重复操作',submission_started=1)
                try:
                    if data.get('reference_asset_id'):
                        form={key:str(value).lower() if isinstance(value,bool) else str(value) for key,value in parameters.items()}
                        with open(source['path'],'rb') as stream:
                            response=await client.post(ACE+'/release_task',data=form,files={'src_audio':(Path(source['path']).name,stream,'application/octet-stream')})
                    else:
                        response=await client.post(ACE+'/release_task',json=parameters)
                    response.raise_for_status()
                    result=response.json()
                    upstream=result['data']['task_id']
                except httpx.HTTPStatusError as exc:
                    raise RuntimeError(f'模型拒绝请求 HTTP {exc.response.status_code}，请核对生成参数') from exc
                except Exception as exc:
                    raise RuntimeError('模型提交失败或结果不明确，请检查模型任务日志后重试') from exc
                update_job(jid,upstream_id=upstream)
            update_job(jid,stage='GPU 音乐生成中')
            deadline=time.monotonic()+3600
            while time.monotonic()<deadline:
                response=await client.post(ACE+'/query_result',json={'task_id_list':[upstream]})
                response.raise_for_status()
                items=response.json().get('data',[])
                item=next((row for row in items if row.get('task_id')==upstream),None)
                if item and item.get('status')==2: raise RuntimeError('模型生成失败，请查看模型日志')
                if item and item.get('status')==1:
                    results=json.loads(item['result']) if isinstance(item['result'],str) else item['result']
                    if not results: raise RuntimeError('模型没有返回音频')
                    url=results[0]['file']
                    if not url.startswith('/v1/audio?'): raise RuntimeError('模型音频地址不符合预期')
                    update_job(jid,stage='保存生成音频')
                    async with client.stream('GET',ACE+url) as audio:
                        audio.raise_for_status()
                        with output.open('wb') as stream:
                            async for chunk in audio.aiter_bytes(): stream.write(chunk)
                    break
                await asyncio.sleep(3)
            else: raise TimeoutError('生成超过 1 小时，请检查上游任务后处理')
    else:raise ValueError('此历史实验任务已停止支持；请选择 ACE-Step 或 YuE2 新建任务')
    if output.stat().st_size<100: raise RuntimeError('音频文件为空')
    with db() as con:
        canceled=con.execute('SELECT cancel FROM jobs WHERE id=?',(jid,)).fetchone()['cancel']
        if canceled:
            con.execute("UPDATE jobs SET state='canceled',stage='已取消',updated=? WHERE id=?",(time.time(),jid))
            output.unlink(missing_ok=True)
            return
        aid=identifier()
        con.execute('INSERT INTO assets VALUES (?,?,?,?,?,?)',(aid,job['project_id'],(data.get('title') or ('旋律试听' if job['type']=='preview' else 'AI 音乐'))+'.wav',str(output),'audio',time.time()))
        con.execute("UPDATE jobs SET state='succeeded',stage='已完成',asset_id=?,updated=? WHERE id=?",(aid,time.time(),jid))
    from .audio_exports import ensure_mp3
    try:await ensure_mp3(aid)
    except Exception:LOG.warning('MP3 export unavailable for asset %s; original WAV retained',aid,exc_info=True)

async def worker():
    while True:
        job=None
        with db() as con:
            con.execute('BEGIN IMMEDIATE')
            row=con.execute("SELECT * FROM jobs WHERE state='queued' AND (type!='generate_yue2' OR NOT EXISTS(SELECT 1 FROM video_jobs WHERE state='running')) ORDER BY created LIMIT 1").fetchone()
            if row:
                job=dict(row)
                con.execute("UPDATE jobs SET state='running',stage='开始执行',updated=? WHERE id=?",(time.time(),job['id']))
        if not job:
            await asyncio.sleep(1); continue
        try:
            await execute_job(job)
        except asyncio.CancelledError: raise
        except Exception as exc:
            LOG.exception('job failed %s',job['id'])
            with db() as con:
                canceled=con.execute('SELECT cancel FROM jobs WHERE id=?',(job['id'],)).fetchone()['cancel']
            update_job(job['id'],state='canceled' if canceled else 'failed',stage='已取消' if canceled else '执行失败',error=str(exc)[:500])

@asynccontextmanager
async def lifespan(app):
    initialize()
    from . import video_backend
    video_backend.initialize(db)
    creative_agent.initialize(db)
    from . import studio_workspace
    studio_workspace.initialize(db)
    from . import gallery
    gallery.initialize(db)
    task=asyncio.create_task(worker())
    video_task=asyncio.create_task(video_backend.worker(ROOT,db))
    yield
    task.cancel()
    video_task.cancel()
    try: await task
    except asyncio.CancelledError: pass
    try: await video_task
    except asyncio.CancelledError: pass

app=FastAPI(title='赋格 Fugue',version='0.3.0-fugue',lifespan=lifespan)

@app.exception_handler(ValueError)
async def value_error(request,exc): return JSONResponse({'detail':str(exc)},status_code=422)

class Login(BaseModel):
    password:str=Field(max_length=200)
    username:str|None=Field(default=None,max_length=64)

class Registration(BaseModel):
    username:str=Field(min_length=3,max_length=32)
    password:str=Field(min_length=8,max_length=128)

attempts={}
def auth_rate(request,bucket,limit):
    from urllib.parse import urlsplit
    origin=request.headers.get('origin')
    if origin and urlsplit(origin).netloc!=request.headers.get('host'):raise HTTPException(403,'请求来源不匹配')
    key=bucket+':'+request.client.host;now=time.time()
    for old in list(attempts):
        attempts[old]=[x for x in attempts[old] if now-x<60]
        if not attempts[old]:del attempts[old]
    recent=attempts.get(key,[])
    if len(recent)>=limit:raise HTTPException(429,'操作过于频繁，请稍后重试')
    attempts[key]=recent+[now]

def issue_session(con,user):
    token=secrets.token_urlsafe(32);digest=hashlib.sha256(token.encode()).hexdigest()
    con.execute('DELETE FROM sessions WHERE expires<?',(time.time(),))
    con.execute('INSERT INTO sessions VALUES (?,?)',(digest,time.time()+86400))
    con.execute('INSERT INTO session_users VALUES (?,?)',(digest,user['id']))
    response=JSONResponse({'ok':True,'user':{'username':user['username'],'role':user['role']}})
    response.set_cookie('music_session',token,httponly=True,samesite='strict',max_age=86400,secure=os.environ.get('COOKIE_SECURE')=='1')
    return response

@app.post('/api/v1/login')
async def login(body:Login,request:Request):
    auth_rate(request,'login',8)
    name=accounts.username(body.username) if body.username else 'admin'
    with db() as con:
        user=con.execute('SELECT * FROM users WHERE username=?',(name,)).fetchone()
        encoded=user['password_hash'] if user else con.execute("SELECT value FROM settings WHERE key='password'").fetchone()['value']
        matches=await asyncio.to_thread(accounts.password_matches,body.password,encoded)
        if not user or not matches:raise HTTPException(401,'账号或密码错误')
        return issue_session(con,user)

@app.post('/api/v1/register',status_code=201)
async def register(body:Registration,request:Request):
    auth_rate(request,'register',5)
    if request.headers.get('x-music-client')!='web':raise HTTPException(403,'缺少请求校验头')
    name=accounts.username(body.username)
    encoded=await asyncio.to_thread(accounts.password_hash,body.password)
    with db() as con:
        con.execute('BEGIN IMMEDIATE')
        if con.execute('SELECT id FROM users WHERE username=?',(name,)).fetchone():raise HTTPException(409,'该账号已被注册，请更换账号或登录')
        user={'id':identifier(),'username':name,'role':'user'}
        con.execute('INSERT INTO users VALUES (?,?,?,?,?)',(user['id'],name,encoded,'user',time.time()))
        response=issue_session(con,user);response.status_code=201;return response

@app.get('/api/v1/me',dependencies=[Depends(require_session)])
def me():
    user=accounts.current_user.get();return {'username':user['username'],'role':user['role']}

@app.post('/api/v1/logout',dependencies=[Depends(require_session)])
def logout(request:Request):
    with db() as con: con.execute('DELETE FROM sessions WHERE token=?',(hashlib.sha256(request.cookies['music_session'].encode()).hexdigest(),))
    response=JSONResponse({'ok':True}); response.delete_cookie('music_session'); return response

@app.get('/api/v1/health')
def health(): return {'status':'ok','version':'0.3.0-fugue'}

@app.get('/api/v1/status',dependencies=[Depends(require_session)])
async def status():
    try:
        async with httpx.AsyncClient(timeout=5,trust_env=False) as client:
            response=await client.get(ACE+'/health')
            ace=response.status_code==200
    except httpx.HTTPError: ace=False
    from .yue2_backend import capability
    from .singing_presets import PRESETS
    return {'ace_ready':ace,'diffsinger_ready':False,'gpu_concurrency':1,'storage':'SQLite WAL + 本地文件','version':'0.3.0-fugue','yue2':capability(ROOT),'default_engine':'ace_step','yue2_presets':PRESETS}

class Project(BaseModel):
    name:str=Field(min_length=1,max_length=120)

@app.get('/api/v1/projects',dependencies=[Depends(require_session)])
def projects():
    condition,params=accounts.scope()
    with db() as con:return [dict(row) for row in con.execute('SELECT * FROM projects WHERE id NOT IN (SELECT project_id FROM deleted_projects) AND '+condition+' ORDER BY created DESC',params)]

@app.get('/api/v1/project-trash',dependencies=[Depends(require_session)])
def project_trash():
    condition,params=accounts.scope('p.id')
    with db() as con:return [dict(r) for r in con.execute('SELECT p.*,d.deleted FROM projects p JOIN deleted_projects d ON d.project_id=p.id WHERE '+condition+' ORDER BY d.deleted DESC',params)]

@app.delete('/api/v1/projects/{pid}',dependencies=[Depends(require_session)])
def delete_project(pid:str):
    with db() as con:
        con.execute('BEGIN IMMEDIATE')
        accounts.authorize(con,pid,include_deleted=True)
        if con.execute("SELECT id FROM jobs WHERE project_id=? AND state='running'",(pid,)).fetchone():raise HTTPException(409,'项目中有任务正在运行，请先取消并等待停止后删除')
        con.execute('INSERT OR IGNORE INTO deleted_projects VALUES (?,?)',(pid,time.time()))
        con.execute("UPDATE jobs SET cancel=1,state='canceled',stage='项目已移入回收站',updated=? WHERE project_id=? AND state='queued'",(time.time(),pid))
    return {'ok':True,'recoverable':True}

@app.post('/api/v1/projects/{pid}/restore',dependencies=[Depends(require_session)])
def restore_project(pid:str):
    with db() as con:
        accounts.authorize(con,pid,include_deleted=True)
        con.execute('DELETE FROM deleted_projects WHERE project_id=?',(pid,))
    return {'ok':True,'jobs_restarted':False}

@app.post('/api/v1/projects',dependencies=[Depends(require_session)])
def create_project(body:Project):
    pid=identifier()
    with db() as con:
        con.execute('INSERT INTO projects VALUES (?,?,?)',(pid,body.name,time.time()))
        con.execute('INSERT INTO project_owners VALUES (?,?)',(pid,accounts.current_user.get()['id']))
    return {'id':pid,'name':body.name}

@app.get('/api/v1/projects/{pid}',dependencies=[Depends(require_session)])
def project(pid:str):
    project_exists(pid)
    with db() as con:
        project=dict(con.execute('SELECT * FROM projects WHERE id=?',(pid,)).fetchone())
        project['versions']=[dict(row) for row in con.execute('SELECT * FROM versions WHERE project_id=? ORDER BY created DESC',(pid,))]
        for version in project['versions']: version['content']=json.loads(version['content'])
        project['jobs']=[dict(row) for row in con.execute('SELECT id,type,state,stage,asset_id,error,created,updated,input FROM jobs WHERE project_id=? AND id NOT IN (SELECT job_id FROM deleted_jobs) ORDER BY created DESC LIMIT 100',(pid,))]
        project['assets']=[dict(row) for row in con.execute('SELECT id,name,kind,created FROM assets WHERE project_id=? ORDER BY created DESC',(pid,))]
        from .asset_center import available
        project['assets']=[a for a in project['assets'] if available(con,'music',a['id'])]
        for job in project['jobs']:
            from .job_progress import describe
            job['progress']=describe(job,ROOT)
            job['stage']=job['progress'].get('stage',job['stage'])
            job_input=json.loads(job.pop('input'))
            job['song_title']=job_input.get('title','')
            mode=job_input.get('yue2_mode','full')
            job['mode_label']={'lyrics_full':'YuE2 纯歌词自动作曲（A）','lyrics_off':'YuE2 纯歌词直接生成（B）'}.get(mode,'YuE2 按谱歌曲')
            job['outputs']=[dict(r) for r in con.execute('SELECT a.id,a.name,ja.role FROM job_assets ja JOIN assets a ON a.id=ja.asset_id WHERE ja.job_id=?',(job['id'],))]
            job['outputs']=[a for a in job['outputs'] if available(con,'music',a['id'])]
            if job['asset_id'] and not available(con,'music',job['asset_id']):job['asset_id']=None
    return project

@app.post('/api/v1/projects/{pid}/imports',dependencies=[Depends(require_session)])
async def upload(pid:str,file:UploadFile=File(...)):
    project_exists(pid)
    content=await file.read(20_000_001)
    if len(content)>20_000_000: raise HTTPException(413,'首期文件限制为 20MB')
    ext=Path(file.filename or '').suffix.lower()
    if ext not in ('.docx','.txt','.mid','.midi','.wav','.mp3','.abc'): raise ValueError('支持 DOCX、TXT、MIDI、WAV、MP3、ABC')
    path=ROOT/'assets'/f'{identifier()}{ext}'
    path.write_bytes(content)
    aid=asset_record(pid,path,Path(file.filename or 'file').name,'reference' if ext in ('.wav','.mp3') else 'source')
    if ext=='.abc':
        from .yue2_score import inspect_abc
        text=content.decode('utf-8-sig');return {'asset_id':aid,'abc':text,'inspection':inspect_abc(text,'full')}
    if ext in ('.wav','.mp3'):
        import subprocess
        result=await asyncio.to_thread(subprocess.run,['ffprobe','-v','error','-show_entries','format=duration','-of','json',str(path)],capture_output=True,text=True,timeout=20)
        try: duration=float(json.loads(result.stdout)['format']['duration'])
        except (ValueError,KeyError): raise ValueError('音频格式无法解码')
        if not 1<=duration<=600: raise ValueError('参考音频时长应为 1 至 600 秒')
        return {'asset_id':aid,'reference':True,'duration':duration}
    if ext=='.docx':
        try: score=parse_text(extract_docx(content))
        except Exception as exc: raise ValueError('DOCX 无法解析，请检查文档格式与大小') from exc
    elif ext=='.txt': score=parse_text(content.decode('utf-8-sig'))
    else:
        import io,mido
        midi=mido.MidiFile(file=io.BytesIO(content))
        score=parse_text('MIDI 导入')
        cursor=0; active={}; events=[]; tempo=500000
        for message in mido.merge_tracks(midi.tracks):
            cursor+=message.time
            if message.type=='set_tempo': tempo=message.tempo
            if message.type=='note_on' and message.velocity:
                active[(message.channel,message.note)]=cursor
            elif message.type in ('note_off','note_on'):
                start=active.pop((message.channel,message.note),None)
                if start is not None:
                    events.append({'id':f'n{len(events)}','start_tick':round(start*480/midi.ticks_per_beat),'duration_tick':max(1,round((cursor-start)*480/midi.ticks_per_beat)),'midi_pitch':message.note,'lyric':''})
        score.update(notes=sorted(events,key=lambda n:n['start_tick']),bpm=round(mido.tempo2bpm(tempo)),issues=[{'bar':0,'message':'请确认单声部、速度并填写唱词'}])
    vid=identifier()
    with db() as con: con.execute('INSERT INTO versions VALUES (?,?,?,?,?)',(vid,pid,dump(score),0,time.time()))
    return {'asset_id':aid,'version_id':vid,'score':score}

class ScoreVersion(BaseModel):
    content:dict
    confirm:bool=False

@app.post('/api/v1/projects/{pid}/score-versions',dependencies=[Depends(require_session)])
def save_score(pid:str,body:ScoreVersion):
    project_exists(pid); validate_score(body.content,body.confirm)
    vid=identifier()
    with db() as con: con.execute('INSERT INTO versions VALUES (?,?,?,?,?)',(vid,pid,dump(body.content),int(body.confirm),time.time()))
    return {'id':vid}

@app.get('/api/v1/versions/{vid}/midi',dependencies=[Depends(require_session)])
def export_midi(vid:str):
    with db() as con: row=con.execute('SELECT content,project_id FROM versions WHERE id=?',(vid,)).fetchone()
    if not row: raise HTTPException(404,'版本不存在')
    project_exists(row['project_id'])
    from fastapi.responses import Response
    return Response(midi_bytes(json.loads(row['content'])),media_type='audio/midi',headers={'Content-Disposition':'attachment; filename="melody.mid"'})

class JobRequest(BaseModel):
    project_id:str
    title:str=Field(default='',max_length=100)
    type:str=Field(pattern='^(generate_song|generate_yue2|preview)$')
    score_version_id:str|None=None
    prompt:str=Field(default='Mandarin pop ballad, gentle electronic, warm piano, intimate vocal',max_length=4000)
    lyrics:str=Field(default='',max_length=20000)
    bpm:int=Field(default=72,ge=30,le=300)
    key:str=Field(default='C Major',max_length=30)
    duration:float=Field(default=47,ge=10,le=600)
    seed:int=Field(default=42,ge=0,le=2147483647)
    reference_asset_id:str|None=None
    cover_strength:float=Field(default=.8,ge=0,le=1)
    abc:str=Field(default='',max_length=100000)
    yue2_mode:str=Field(default='full',pattern='^(full|melody|lyrics_full|lyrics_off)$')

@app.post('/api/v1/jobs',dependencies=[Depends(require_session)],status_code=202)
def submit(body:JobRequest,idempotency_key:str|None=Header(default=None)):
    project_exists(body.project_id)
    if body.score_version_id:
        with db() as con:
            if not con.execute('SELECT id FROM versions WHERE id=? AND project_id=?',(body.score_version_id,body.project_id)).fetchone():raise ValueError('谱面版本不属于当前项目')
    data=body.model_dump()
    from .lyrics_agent import title_text
    if not data['title'] and body.score_version_id:
        with db() as con:
            version=con.execute('SELECT content FROM versions WHERE id=? AND project_id=?',(body.score_version_id,body.project_id)).fetchone()
        data['title']=str(json.loads(version['content']).get('title',''))
    data['title']=title_text(data['title'])
    commit_file=ROOT/'ace-commit.txt'
    data['runtime']={'platform':'0.3.0-fugue','model':'acestep-v15-turbo','ace_commit':commit_file.read_text().strip() if commit_file.exists() else 'unconfigured'}
    if body.type=='generate_yue2':
        from .yue2_backend import require_ready
        from .yue2_score import inspect_abc
        require_ready(ROOT)
        if body.reference_asset_id:raise ValueError('YuE2 本接口使用歌词和 ABC 曲谱，不接受参考音频')
        if not body.lyrics.strip() or not body.prompt.strip():raise ValueError('请填写完整歌词与音乐风格')
        from .yue2_request import PURE_MODES
        if body.yue2_mode in PURE_MODES:
            if body.abc.strip():raise ValueError('纯歌词模式不接受ABC曲谱，请清空或切换按谱模式')
            data['score_inspection']=None
        else:data['score_inspection']=inspect_abc(body.abc,body.yue2_mode)
        data['runtime']={'platform':'0.3.0-fugue','model':'m-a-p/YuE2-3B','decoder':'m-a-p/YuE2-Vae','usage_mode':'noncommercial-research'}
    if body.type=='preview':
        with db() as con: row=con.execute('SELECT content FROM versions WHERE id=? AND project_id=?',(body.score_version_id,body.project_id)).fetchone()
        if not row: raise ValueError('请先保存曲谱版本')
        data['score']=json.loads(row['content']); validate_score(data['score'])
    if body.reference_asset_id:
        with db() as con: reference=con.execute("SELECT id FROM assets WHERE id=? AND project_id=? AND kind='reference'",(body.reference_asset_id,body.project_id)).fetchone()
        if not reference: raise ValueError('参考音频无效')
    jid=identifier(); now=time.time(); payload=dump(data)
    with db() as con:
        con.execute('BEGIN IMMEDIATE')
        if idempotency_key:
            row=con.execute('SELECT id,input FROM jobs WHERE idem=?',(idempotency_key,)).fetchone()
            if row:
                if row['input']!=payload: raise HTTPException(409,'幂等键已用于不同参数')
                return {'id':row['id']}
        if con.execute('SELECT project_id FROM deleted_projects WHERE project_id=?',(body.project_id,)).fetchone():raise HTTPException(409,'项目已删除，请先恢复')
        con.execute('INSERT INTO jobs (id,project_id,type,state,stage,input,created,updated,idem) VALUES (?,?,?,?,?,?,?,?,?)',
                    (jid,body.project_id,body.type,'queued','等待执行',payload,now,now,idempotency_key))
    return {'id':jid}

@app.post('/api/v1/jobs/{jid}/cancel',dependencies=[Depends(require_session)])
def cancel(jid:str):
    with db() as con:
        row=con.execute('SELECT state,project_id FROM jobs WHERE id=?',(jid,)).fetchone()
        if not row: raise HTTPException(404,'任务不存在')
        project_exists(row['project_id'])
        if row['state']=='queued': con.execute("UPDATE jobs SET cancel=1,state='canceled',stage='已取消' WHERE id=?",(jid,))
        elif row['state']=='running': con.execute("UPDATE jobs SET cancel=1,stage='已请求取消，等待模型释放资源' WHERE id=?",(jid,))
    return {'ok':True}

@app.get('/api/v1/jobs/{jid}',dependencies=[Depends(require_session)])
def job_detail(jid:str):
    with db() as con: row=con.execute('SELECT * FROM jobs WHERE id=?',(jid,)).fetchone()
    if not row: raise HTTPException(404,'任务不存在')
    with db() as con:accounts.authorize(con,row['project_id'],include_deleted=True)
    result=dict(row);result['input']=json.loads(result['input']);result.pop('idem',None)
    from .job_progress import describe
    result['progress']=describe(result,ROOT)
    result['stage']=result['progress'].get('stage',result['stage'])
    return result

@app.delete('/api/v1/jobs/{jid}',dependencies=[Depends(require_session)])
def delete_job(jid:str):
    from .job_progress import TERMINAL
    with db() as con:
        con.execute('BEGIN IMMEDIATE')
        row=con.execute('SELECT project_id,state FROM jobs WHERE id=?',(jid,)).fetchone()
        if not row:raise HTTPException(404,'任务不存在')
        accounts.authorize(con,row['project_id'])
        if row['state'] not in TERMINAL:raise HTTPException(409,'请先取消任务并等待停止，再删除记录')
        con.execute('INSERT OR IGNORE INTO deleted_jobs VALUES (?,?)',(jid,time.time()))
    return {'ok':True,'recoverable':True,'audio_files_deleted':False}

@app.get('/api/v1/projects/{pid}/job-trash',dependencies=[Depends(require_session)])
def job_trash(pid:str):
    project_exists(pid)
    with db() as con:return [dict(r) for r in con.execute('SELECT j.id,j.type,j.state,j.stage,j.created,d.deleted FROM jobs j JOIN deleted_jobs d ON d.job_id=j.id WHERE j.project_id=? ORDER BY d.deleted DESC',(pid,))]

@app.post('/api/v1/jobs/{jid}/restore',dependencies=[Depends(require_session)])
def restore_job(jid:str):
    with db() as con:
        row=con.execute('SELECT project_id FROM jobs WHERE id=?',(jid,)).fetchone()
        if not row:raise HTTPException(404,'任务不存在')
        accounts.authorize(con,row['project_id']);con.execute('DELETE FROM deleted_jobs WHERE job_id=?',(jid,))
    return {'ok':True,'job_restarted':False}

@app.post('/api/v1/jobs/{jid}/retry',dependencies=[Depends(require_session)],status_code=202)
def retry(jid:str):
    with db() as con:
        row=con.execute('SELECT * FROM jobs WHERE id=?',(jid,)).fetchone()
        if not row: raise HTTPException(404,'任务不存在')
        project_exists(row['project_id'])
        if con.execute('SELECT job_id FROM deleted_jobs WHERE job_id=?',(jid,)).fetchone():raise HTTPException(409,'请先从记录回收站恢复，再重新生成')
        if row['state'] not in ('failed','canceled'): raise HTTPException(409,'仅可重试失败或已取消的任务')
        if row['type']=='generate_yue2':
            from .yue2_backend import require_ready
            require_ready(ROOT)
        elif row['type'] not in ('generate_song','preview'):raise ValueError('历史实验任务不能重试')
        data=json.loads(row['input']);data['retry_of']=jid
        new=identifier();now=time.time()
        con.execute('INSERT INTO jobs (id,project_id,type,state,stage,input,created,updated) VALUES (?,?,?,?,?,?,?,?)',
                    (new,row['project_id'],row['type'],'queued','等待重试',dump(data),now,now))
    return {'id':new}

@app.get('/api/v1/assets/{aid}/download',dependencies=[Depends(require_session)])
async def download(aid:str,format:Literal['original','mp3']='original'):
    from .asset_center import require_available
    with db() as con:
        row=con.execute('SELECT * FROM assets WHERE id=?',(aid,)).fetchone()
        require_available(con,'music',aid)
    if not row or not Path(row['path']).is_file(): raise HTTPException(404,'文件不存在')
    project_exists(row['project_id'])
    if format=='mp3':
        from .audio_exports import ensure_mp3
        row=await ensure_mp3(aid)
        with db() as con:require_available(con,'music',aid)
        project_exists(row['project_id'])
        return FileResponse(row['path'],filename=row['name'],media_type='audio/mpeg')
    return FileResponse(row['path'],filename=row['name'])

class Yue2ScoreRequest(BaseModel):
    content:dict
    mode:str=Field(default='full',pattern='^(full|melody)$')
class Yue2AbcRequest(BaseModel):
    abc:str=Field(min_length=1,max_length=100000)
    mode:str=Field(default='full',pattern='^(full|melody)$')
class EngineSwitch(BaseModel):
    enabled:bool
class WordCalibrationRequest(BaseModel):
    source_asset_id:str
    basis:str=Field(default='C4',pattern='^(C4|C3)$')
    bpm:int|None=Field(default=None,ge=30,le=300)
    lyrics:str|None=Field(default=None,max_length=20000)

class PhraseBreathingRequest(BaseModel):
    content:dict
    mode:str=Field(default='full',pattern='^(full|melody)$')

@app.post('/api/v1/projects/{pid}/phrase-breathing',dependencies=[Depends(require_session)])
def phrase_breathing(pid:str,body:PhraseBreathingRequest):
    from .phrase_breathing import add_phrase_breaths,BREATH_PROMPT
    from .yue2_score import score_to_abc
    project_exists(pid)
    score=add_phrase_breaths(body.content);converted=score_to_abc(score,body.mode)
    vid=identifier();folder=ROOT/'calibration'/vid;folder.mkdir(parents=True,exist_ok=True)
    path=folder/'句尾换气调整记录.json';path.write_text(dump(score['phrase_breathing']),encoding='utf-8')
    aid=identifier();now=time.time()
    with db() as con:
        con.execute('INSERT INTO versions VALUES(?,?,?,?,?)',(vid,pid,dump(score),0,now))
        con.execute('INSERT INTO assets VALUES(?,?,?,?,?,?)',(aid,pid,path.name,str(path),'project',now))
    return {**converted,'score':score,'version_id':vid,'report_asset_id':aid,'report':score['phrase_breathing'],'prompt_suffix':BREATH_PROMPT}

@app.post('/api/v1/projects/{pid}/yue2-calibrations',dependencies=[Depends(require_session)])
def calibrate_word(pid:str,body:WordCalibrationRequest):
    from .document_calibration import parse_document,normalize_lyrics
    from .yue2_score import score_to_abc,section_label
    import re
    project_exists(pid)
    with db() as con:source=con.execute('SELECT * FROM assets WHERE id=? AND project_id=?',(body.source_asset_id,pid)).fetchone()
    if not source or source['kind']!='source' or Path(source['path']).suffix.lower()!='.docx':raise ValueError('请选择本项目的原始 Word 文档')
    content=Path(source['path']).read_bytes();score=parse_document(extract_docx(content))
    if score['issues']:raise ValueError('仍有简谱语法需要校对：'+'；'.join(i['message'] for i in score['issues'][:5]))
    score['source_lyrics']=score['lyrics']
    if body.lyrics and body.lyrics.strip():
        if normalize_lyrics(body.lyrics)!=normalize_lyrics(score['lyrics']):raise ValueError('左侧歌词与Word中的歌词内容不一致，请先核对，平台不会静默替换或删除唱词')
        score['lyrics']=body.lyrics
    tags={'verse':'Verse','pre-chorus':'Pre-Chorus','chorus':'Chorus','bridge':'Bridge','outro':'Outro','intro':'Intro','interlude':'Instrumental'}
    score['lyrics']=re.sub(r'\[([^\]]+)\]',lambda m:'['+tags[section_label(m.group(1))]+']',score['lyrics'])
    if body.bpm is not None:score['bpm']=body.bpm
    shift=-12 if body.basis=='C3' else 0
    for group in ['notes','source_notes']:
        for note in score[group]:note['midi_pitch']+=shift
    score['octave_basis']='1='+body.basis+'，用户选择的试听解释'
    score['register_adjustment']={'semitones':shift,'original_octave_unspecified':True,'declared_range_conflict':'unresolved'}
    conversion=score_to_abc(score)
    vid=identifier();folder=ROOT/'calibration'/vid;folder.mkdir(parents=True,exist_ok=True)
    report={'source_asset_id':body.source_asset_id,'source_sha256':hashlib.sha256(content).hexdigest(),'original_document_modified':False,
            'source_note_count':len(score['source_notes']),'calibrated_note_count':len(score['notes']),'syllables':len(normalize_lyrics(score['lyrics'])),
            'basis':body.basis,'bpm':score['bpm'],'adjustments':score['adjustments'],'warnings':score['warnings'],
            'output_lyric_and_pitch_accuracy':'not verified','policy':'同音拆分与连音解释；保留原音符位置、小节长度和音高顺序，另存草稿'}
    path=folder/'Word配字校准记录.json';path.write_text(dump(report),encoding='utf-8');aid=identifier();now=time.time()
    with db() as con:
        con.execute('INSERT INTO versions VALUES(?,?,?,?,?)',(vid,pid,dump(score),0,now))
        con.execute('INSERT INTO assets VALUES(?,?,?,?,?,?)',(aid,pid,path.name,str(path),'project',now))
    return {**conversion,'score':score,'version_id':vid,'report_asset_id':aid,'report':report}

@app.post('/api/v1/yue2/score',dependencies=[Depends(require_session)])
def yue2_score(body:Yue2ScoreRequest):
    from .yue2_score import score_to_abc
    return score_to_abc(body.content,body.mode)

@app.post('/api/v1/yue2/validate',dependencies=[Depends(require_session)])
def yue2_validate(body:Yue2AbcRequest):
    from .yue2_score import inspect_abc
    return inspect_abc(body.abc,body.mode)

@app.put('/api/v1/engines/yue2',dependencies=[Depends(require_session)])
def switch_yue2(body:EngineSwitch):
    accounts.require_admin()
    from .yue2_backend import capability,settings
    c=capability(ROOT)
    if body.enabled and (not c['installed'] or c['usage_mode'] not in ('noncommercial-research','commercial-authorized')):raise ValueError('独立模型安装或使用条件尚未就绪')
    data={**settings(ROOT),'enabled':body.enabled};p=ROOT/'yue2-settings.json';tmp=p.with_suffix('.tmp');tmp.write_text(dump(data));os.replace(tmp,p)
    if not body.enabled:
        with db() as con:
            con.execute("UPDATE jobs SET state='canceled',cancel=1,stage='YuE2已停用，任务已取消',updated=? WHERE type='generate_yue2' AND state='queued'",(time.time(),))
            con.execute("UPDATE jobs SET cancel=1,stage='YuE2已停用，正在停止生成',updated=? WHERE type='generate_yue2' AND state='running'",(time.time(),))
    return capability(ROOT)

from .lyrics_agent import router_for
app.include_router(router_for(ROOT,require_session,project_exists))

# Pydantic's default validation response includes rejected input values. Never
# echo a malformed API key back to the browser in an error response.
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
@app.exception_handler(RequestValidationError)
async def private_settings_validation(request:Request,exc:RequestValidationError):
    if request.url.path=='/api/v1/lyrics-agent/settings':
        return JSONResponse(status_code=422,content={'detail':[{'loc':list(e['loc']),'msg':e['msg'],'type':e['type']} for e in exc.errors()]})
    return await request_validation_exception_handler(request,exc)
from . import video_backend
app.include_router(video_backend.router_for(ROOT,db,require_session))
from . import studio_workspace
app.include_router(studio_workspace.router_for(ROOT,db,require_session))
from . import gallery
app.include_router(gallery.router_for(ROOT,db,require_session))
from . import asset_center
app.include_router(asset_center.router_for(ROOT,db,require_session))
from . import digital_human
app.include_router(digital_human.router_for(ROOT,db,require_session))
from . import creative_agent
app.include_router(creative_agent.router_for(ROOT,db,require_session))
app.mount('/',StaticFiles(directory=Path(__file__).parent/'static',html=True),name='web')
