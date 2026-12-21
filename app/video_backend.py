"""Authenticated video assets and durable, serialized H3 tasks."""
import asyncio,contextlib,logging,hashlib,json,os,re,secrets,signal,time,uuid
from pathlib import Path
from typing import Literal
from fastapi import APIRouter,Depends,File,HTTPException,UploadFile,Query
from fastapi.responses import FileResponse
from pydantic import BaseModel,Field
from .video_references import infer_bindings
from . import image_backend

RATIOS=['16:9','9:16','1:1','4:3','3:4']
from .h3_resolution import RESOLUTIONS,HD,dimensions

def highres_ready():
    p=Path(os.environ.get('FUGUE_OPEN_H3_CONFIG','/data/bld/open-h3-regenerate/config.json'))
    try:
        cfg=json.loads(p.read_text());return Path(cfg['verified']).is_file() and Path(cfg['accepted']).is_file()
    except (OSError,ValueError,KeyError):return False
STAGES={'waiting_gpu':'等待 GPU 空闲','loading_model':'加载 H3 模型','queued':'等待推理','encoding':'编码参考素材','sampling':'生成视频','decoding':'解码音视频','fetching':'保存视频','loading':'加载模型'}
PROCESSES={}

def config_path():return Path(os.environ.get('FUGUE_H3_CONFIG','/nonexistent/fugue-h3.json'))
def configured():return config_path().is_file()
def initialize(db):
    with db() as con:
        con.executescript('''CREATE TABLE IF NOT EXISTS video_assets(id TEXT PRIMARY KEY,user_id TEXT NOT NULL,name TEXT NOT NULL,path TEXT NOT NULL,created REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS video_jobs(id TEXT PRIMARY KEY,user_id TEXT NOT NULL,state TEXT NOT NULL,stage TEXT NOT NULL,input TEXT NOT NULL,output TEXT,error TEXT,created REAL NOT NULL,updated REAL NOT NULL,cancel INTEGER DEFAULT 0,progress INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS video_removed_assets(id TEXT PRIMARY KEY);''')
        con.execute("UPDATE video_jobs SET state='failed',stage='服务重启，任务已停止',error='请核对上次生成情况后手动重试',updated=? WHERE state='running'",(time.time(),))

class Reference(BaseModel):
    asset_id:str=Field(pattern=r'^[a-f0-9]{32}$')
    tag:str=Field(pattern=r'^图[1-9][0-9]?$')
    role:Literal['first','last','reference']='reference'
class VideoRequest(BaseModel):
    white_studio:bool=False
    commerce:Literal['main','scene','poster','ad']|None=None
    kind:Literal['video','image']='video'
    model:Literal['minimax-h3-int8','qwen-image','minimax-h3-image']='minimax-h3-int8'
    prompt:str=Field(min_length=1,max_length=6000)
    ratio:str='16:9'
    resolution:str='768P'
    duration:int=Field(default=5,ge=5,le=15)
    seed:int=Field(default=42,ge=0,le=2147483647)
    references:list[Reference]=Field(default_factory=list,max_length=8)

def prepare(body,lookup):
    if body.kind=='image':return image_backend.prepare(body,lookup)
    if body.model!='minimax-h3-int8':raise HTTPException(422,'请选择视频模型')
    if body.ratio not in RATIOS or body.resolution not in RESOLUTIONS:raise HTTPException(422,'该模型不支持此画幅或清晰度')
    if not body.prompt.strip():raise HTTPException(422,'请输入视频描述')
    tags=[r.tag for r in body.references]
    if len(tags)!=len(set(tags)) or len({r.asset_id for r in body.references})!=len(tags):raise HTTPException(422,'参考图或引用名称重复')
    bindings=infer_bindings(body.prompt,body.references)
    if body.references and not bindings:raise HTTPException(422,'已上传的图片尚未引用，请在描述中使用 @图N，或移除图片后进行纯文字生成')
    resolved=[Reference(**item) for item in bindings]
    paths={r.tag:lookup(r.asset_id) for r in body.references}
    # @图N resolves to a specific native conditioning index or keyframe role.
    prompt=body.prompt;index=0
    for ref in resolved:
        index+=ref.role=='reference'
        replacement={'first':'首帧画面','last':'尾帧画面','reference':f'参考图{index}'}[ref.role]
        prompt=re.sub(re.escape('@'+ref.tag)+r'(?![0-9])',lambda _:replacement,prompt)
    value=body.model_dump();value['references']=bindings;value.update(compiled_prompt=prompt,first=None,last=None,reference_paths=[])
    for ref in resolved:
        if ref.role=='reference':value['reference_paths'].append(paths[ref.tag])
        else:value[ref.role]=paths[ref.tag]
    value['workflow']='reference' if value['reference_paths'] else 'first_last'
    return value

def failed_draft(root,row,value):
    if (row['state']!='failed' or value.get('operation') or value.get('kind')!='video'
            or value.get('resolution') not in ('1080P','2K') or row['progress']<53):
        return None
    path=root/'video'/'jobs'/row['id']/'draft-768p.mp4'
    return path if path.is_file() and path.stat().st_size>100 else None


def generation_error(lines,hd=False):
    detail=' '.join(lines).lower()
    if any(term in detail for term in ('outofmemoryerror','out of memory','would exceed allowed memory','batch_size to a large number')):
        if hd:return '高清处理时显存不足，可重试高清或选择较低分辨率。'
        return '生成时显存不足，请降低分辨率或缩短视频时长后重试。'
    if 'no space left on device' in detail:return '服务器存储空间不足，请联系管理员。'
    if hd:return '高清处理失败，请重试或下载原片。'
    return '生成失败，请查看服务日志。'


def router_for(root,db,require_session):
    from . import accounts
    router=APIRouter(prefix='/api/v1/video',dependencies=[Depends(require_session)])
    def uid():return accounts.current_user.get()['id']
    def asset(aid,con=None,history=False):
        if con is None:
            with db() as connection:return asset(aid,connection,history)
        row=con.execute('SELECT a.*,EXISTS(SELECT 1 FROM video_removed_assets r WHERE r.id=a.id) AS removed FROM video_assets a WHERE a.id=? AND a.user_id=?',(aid,uid())).fetchone()
        if not row or (row['removed'] and not history) or not Path(row['path']).is_file():raise HTTPException(404,'参考图片不存在或已移除，请重新上传')
        return row
    def job(jid):
        with db() as con:row=con.execute('SELECT * FROM video_jobs WHERE id=? AND user_id=?',(jid,uid())).fetchone()
        if not row:raise HTTPException(404,'视频任务不存在')
        return row
    @router.get('/models')
    def models():return {'models':[{'id':'minimax-h3-int8','name':'MiniMax H3 · INT8','kind':'video','ready':configured(),'ratios':RATIOS,'resolutions':RESOLUTIONS,'default_resolution':'768P','highres_ready':highres_ready(),'duration_min':5,'duration_max':15,'reference_limit':6,'roles':['first','last','reference']}]+image_backend.models(), 'ready':configured()}
    @router.post('/interpret')
    def interpret(body:VideoRequest):
        if body.kind=='image':
            value=image_backend.prepare(body,lambda aid:asset(aid)['path'])
            return {'bindings':value['references'],'unused':[ref.tag for ref in body.references if ref.tag not in {item['tag'] for item in value['references']}]}
        for ref in body.references:asset(ref.asset_id)
        bindings=infer_bindings(body.prompt,body.references)
        return {'bindings':bindings,'unused':[ref.tag for ref in body.references if ref.tag not in {item['tag'] for item in bindings}]}
    @router.post('/references',status_code=201)
    async def upload(file:UploadFile=File(...)):
        from PIL import Image,ImageOps,UnidentifiedImageError
        import io
        content=await file.read(30*1024*1024+1)
        if len(content)>30*1024*1024:raise HTTPException(413,'参考图片不能超过30MB')
        try:
            with Image.open(io.BytesIO(content)) as image:
                if image.format not in ('PNG','JPEG','WEBP') or image.width*image.height>16_000_000:raise ValueError()
                image=ImageOps.exif_transpose(image);image.load();image=image.convert('RGB')
        except (UnidentifiedImageError,OSError,ValueError,Image.DecompressionBombError):raise HTTPException(422,'请选择有效的 PNG、JPEG 或 WebP 图片，最大1600万像素') from None
        aid=secrets.token_hex(16);folder=root/'video'/'references'/uid();folder.mkdir(parents=True,exist_ok=True)
        path=folder/(aid+'.png');image.save(path,'PNG');path.chmod(0o600)
        name=Path(file.filename or '参考图').name[:120]
        with db() as con:con.execute('INSERT INTO video_assets(id,user_id,name,path,created) VALUES(?,?,?,?,?)',(aid,uid(),name,str(path),time.time()))
        return {'id':aid,'name':name,'url':'/api/v1/video/references/'+aid}
    @router.get('/references/{aid}')
    def preview(aid:str):return FileResponse(asset(aid)['path'],media_type='image/png',headers={'Cache-Control':'private, no-store'})
    @router.delete('/references/{aid}')
    def remove_reference(aid:str):
        with db() as con:
            # Serialize removal with job snapshot creation; no accepted task can
            # lose its image between validation and being written to the queue.
            con.execute('BEGIN IMMEDIATE')
            row=con.execute('SELECT * FROM video_assets WHERE id=? AND user_id=?',(aid,uid())).fetchone()
            if not row:return {'removed':True,'retained_for_history':False}
            used=bool(con.execute("SELECT 1 FROM video_jobs j, json_each(j.input,'$.references') r WHERE j.user_id=? AND json_extract(r.value,'$.asset_id')=? LIMIT 1",(uid(),aid)).fetchone())
            if used:con.execute('INSERT OR IGNORE INTO video_removed_assets(id) VALUES(?)',(aid,))
            else:
                # Leave the row available if filesystem cleanup fails.
                Path(row['path']).unlink(missing_ok=True)
                con.execute('DELETE FROM video_removed_assets WHERE id=?',(aid,))
                con.execute('DELETE FROM video_assets WHERE id=? AND user_id=?',(aid,uid()))
        return {'removed':True,'retained_for_history':used}
    @router.post('/jobs',status_code=202)
    def submit(body:VideoRequest):
        if body.commerce and (body.commerce=='ad')!=(body.kind=='video'):
            raise HTTPException(422,'电商模板与生成类型不符')
        if not (image_backend.configured() if body.kind=='image' else configured()):raise HTTPException(503,'所选生成服务尚未配置')
        if body.kind=='video' and body.resolution in HD and not highres_ready():raise HTTPException(503,'Open-H3-Regenerate 权重尚在准备，请稍后重试或选择 768P')
        jid=uuid.uuid4().hex;now=time.time()
        with db() as con:
            con.execute('BEGIN IMMEDIATE')
            value=prepare(body,lambda aid:asset(aid,con)['path'])
            if con.execute("SELECT 1 FROM video_jobs WHERE user_id=? AND state IN ('queued','running')",(uid(),)).fetchone():raise HTTPException(409,'已有视频任务在处理，请等待或取消')
            con.execute('INSERT INTO video_jobs(id,user_id,state,stage,input,created,updated) VALUES(?,?,?,?,?,?,?)',(jid,uid(),'queued','等待生成',json.dumps(value,ensure_ascii=False),now,now))
        return {'id':jid}
    def public(row):
        from .asset_center import available
        with db() as con:visible=available(con,'generated',row['id'])
        value=json.loads(row['input'])
        draft=failed_draft(root,row,value) if visible else None
        error=row['error']
        if error and 'batch_size to a large number' in error:error=generation_error([error],bool(draft))
        control={'depth':'H3 深度','pose':'H3 骨骼姿态','lines':'H3 建筑线条','canny':'H3 轮廓边缘','duo':'H3 深度 + 骨骼','camera':'Wan 2.1 相机轨迹'}.get(value.get('mode','depth'),'白模')
        return {k:row[k] for k in ['id','state','stage','error','created','updated','progress']}|{'draft_ready':bool(draft),'error':error,'commerce':value.get('commerce'),'kind':value.get('kind','video'),'model_name':('赋格 · 创作助手' if value.get('operation')=='agent_finish' else control+' · 控制预览' if value.get('operation')=='motion_controls' else control+' · 成片' if value.get('operation')=='motion_finish' else '空间预演 · Blender' if value.get('operation')=='spatial' else '片段拼接 · FFmpeg' if value.get('operation')=='concat' else 'MiniMax H3 · 导演台' if value.get('operation')=='director' else 'SenseNova-Realita · 数字人' if value.get('operation')=='digital_human' else image_backend.MODELS.get(value['model'],'MiniMax H3 · INT8')),'width':value.get('width'),'height':value.get('height'),'engine':value.get('engine'),'prompt':value['prompt'],'model':value['model'],'ratio':value['ratio'],'resolution':value['resolution'],'duration':value['duration'],'seed':value.get('seed',42),'references':value['references'],'url':'/api/v1/video/jobs/'+row['id']+'/output' if row['state']=='succeeded' and visible else None}
    @router.get('/history')
    def history(commerce:bool=False,offset:int=Query(0,ge=0),limit:int=Query(24,ge=1,le=60),q:str=Query('',max_length=100),state:Literal['all','succeeded','running','failed','canceled']='all',kind:Literal['all','video','image']='all'):
        where='user_id=?';params=[uid()]
        if commerce:where+=" AND json_extract(input,'$.commerce') IS NOT NULL"
        if kind!='all':where+=" AND COALESCE(json_extract(input,'$.kind'),'video')=?";params.append(kind)
        if q.strip():
            where+=" AND instr(lower(json_extract(input,'$.prompt')),lower(?))>0";params.append(q.strip())
        if state=='running':where+=" AND state IN ('queued','running')"
        elif state!='all':where+=' AND state=?';params.append(state)
        with db() as con:
            total=con.execute('SELECT COUNT(*) FROM video_jobs WHERE '+where,params).fetchone()[0]
            items=[public(row) for row in con.execute('SELECT * FROM video_jobs WHERE '+where+' ORDER BY created DESC,id DESC LIMIT ? OFFSET ?',(*params,limit,offset))]
        return {'items':items,'total':total,'offset':offset,'limit':limit}
    @router.get('/jobs')
    def jobs():
        with db() as con:return [public(r) for r in con.execute('SELECT * FROM video_jobs WHERE user_id=? ORDER BY created DESC LIMIT 50',(uid(),))]
    @router.get('/jobs/{jid}')
    def detail(jid:str):return public(job(jid))
    @router.post('/jobs/{jid}/references')
    def restore_references(jid:str):
        import shutil
        source=job(jid);references=json.loads(source['input'])['references'];created=[];result=[]
        try:
            with db() as con:
                con.execute('BEGIN IMMEDIATE')
                for ref in references:
                    original=asset(ref['asset_id'],con,history=True);aid=secrets.token_hex(16)
                    path=root/'video'/'references'/uid()/(aid+'.png');path.parent.mkdir(parents=True,exist_ok=True)
                    created.append(path);shutil.copyfile(original['path'],path);path.chmod(0o600)
                    con.execute('INSERT INTO video_assets(id,user_id,name,path,created) VALUES(?,?,?,?,?)',(aid,uid(),original['name'],str(path),time.time()))
                    from .resource_provenance import mark
                    mark(con,aid,uid(),'reference:'+ref['asset_id'])
                    result.append({**ref,'asset_id':aid,'name':original['name']})
        except Exception:
            for path in created:path.unlink(missing_ok=True)
            raise
        return {'references':result}
    def draft_for(jid):
        source=job(jid)
        from .asset_center import require_available
        with db() as con:require_available(con,'generated',jid)
        value=json.loads(source['input'])
        path=failed_draft(root,source,value)
        if not path:raise HTTPException(404,'此任务没有可恢复的高清原片')
        return path,value

    @router.get('/jobs/{jid}/draft')
    def download_draft(jid:str):
        path,_=draft_for(jid)
        return FileResponse(path,media_type='video/mp4',filename='Fugue-'+jid[:8]+'-768P.mp4',headers={'Cache-Control':'private, no-store'})

    @router.post('/jobs/{jid}/resume-hd',status_code=202)
    def resume_hd(jid:str):
        path,value=draft_for(jid)
        if not configured() or not highres_ready():raise HTTPException(503,'高清重生成服务尚未就绪')
        new=uuid.uuid4().hex;now=time.time()
        value.update(resume_hd=True,regenerate_of=jid)
        folder=path.parent.parent/new
        with db() as con:
            con.execute('BEGIN IMMEDIATE')
            if con.execute("SELECT 1 FROM video_jobs WHERE user_id=? AND state IN ('queued','running')",(uid(),)).fetchone():
                raise HTTPException(409,'已有任务在处理，请等待或取消')
            folder.mkdir(mode=0o700)
            try:os.link(path,folder/path.name)
            except OSError:
                import shutil
                shutil.copyfile(path,folder/path.name)
            con.execute('INSERT INTO video_jobs(id,user_id,state,stage,input,created,updated) VALUES(?,?,?,?,?,?,?)',(new,uid(),'queued','等待继续高清处理',json.dumps(value,ensure_ascii=False),now,now))
        return {'id':new,'source_id':jid}

    @router.post('/jobs/{jid}/regenerate',status_code=202)
    def regenerate(jid:str):
        source=job(jid);value=json.loads(source['input'])
        if value.get('operation')=='agent_finish':raise HTTPException(409,'请在创作助手中重新合成')
        if value.get('operation')=='director':raise HTTPException(409,'请在导演工作台中选中对应镜头重新生成')
        if value.get('operation')=='digital_human':raise HTTPException(409,'请在数字人工作台重新提交，以保持人物和声音输入完整')
        if value.get('operation')=='concat':raise HTTPException(409,'请在片段拼接节点中调整输入并重新提交')
        if value.get('operation')=='spatial':raise HTTPException(409,'请进入空间预演工作室，保存场景后重新渲染')
        if value.get('operation') in ('motion_controls','motion_finish'):raise HTTPException(409,'请在白模转成片节点中重新提交，以保持控制序列和外观绑定一致')
        image=value.get('kind')=='image'
        if not (image_backend.configured() if image else configured()):raise HTTPException(503,'所选生成服务尚未配置')
        if not image and value.get('resolution') in HD and not highres_ready():raise HTTPException(503,'高清重生成服务尚未就绪')
        if source['state'] in ('queued','running'):raise HTTPException(409,'当前版本仍在生成，请等待完成')
        if image:image_backend.dimensions(value['ratio'],value['resolution'])
        elif value['ratio'] not in RATIOS or value['resolution'] not in RESOLUTIONS or not 5<=value['duration']<=15:raise HTTPException(422,'该历史版本的参数当前不受支持')
        value.pop('resume_hd',None)
        # Guarantee a different seed even if the random draw matches the source.
        seed=(value.get('seed',42)+1+secrets.randbelow(2147483647))%2147483648
        value.update(first=None,last=None,reference_paths=[],seed=seed,regenerate_of=jid)
        new=uuid.uuid4().hex;now=time.time()
        with db() as con:
            con.execute('BEGIN IMMEDIATE')
            for ref in value['references']:
                path=asset(ref['asset_id'],con,history=True)['path']
                if ref['role']=='reference':value['reference_paths'].append(path)
                else:value[ref['role']]=path
            if con.execute("SELECT 1 FROM video_jobs WHERE user_id=? AND state IN ('queued','running')",(uid(),)).fetchone():raise HTTPException(409,'已有视频任务在处理，请等待或取消')
            con.execute('INSERT INTO video_jobs(id,user_id,state,stage,input,created,updated) VALUES(?,?,?,?,?,?,?)',(new,uid(),'queued','等待重新生成',json.dumps(value,ensure_ascii=False),now,now))
        return {'id':new,'source_id':jid}
    @router.get('/jobs/{jid}/poster')
    async def poster(jid:str):
        from .asset_center import require_available
        with db() as con:require_available(con,'generated',jid)
        import shutil,subprocess
        row=job(jid)
        if row['state']!='succeeded' or not row['output'] or not Path(row['output']).is_file():raise HTTPException(404,'预览图尚未生成')
        if json.loads(row['input']).get('kind')=='image':return FileResponse(row['output'],media_type='image/png',headers={'Cache-Control':'private, no-store'})
        target=Path(row['output']).with_name('poster.jpg')
        if not target.exists():
            binary=shutil.which(os.environ.get('FFMPEG_BINARY','ffmpeg'))
            if not binary:raise HTTPException(503,'预览图暂不可用')
            temporary=target.with_name('.poster-'+secrets.token_hex(6)+'.jpg')
            try:
                result=await asyncio.to_thread(subprocess.run,[binary,'-nostdin','-v','error','-y','-i',row['output'],'-frames:v','1','-vf','scale=480:-2',str(temporary)],capture_output=True,timeout=20)
                if result.returncode or not temporary.exists():raise HTTPException(503,'预览图暂不可用')
                temporary.replace(target)
            except subprocess.TimeoutExpired:raise HTTPException(503,'预览图暂不可用') from None
            finally:temporary.unlink(missing_ok=True)
        return FileResponse(target,media_type='image/jpeg',headers={'Cache-Control':'private, max-age=300'})
    @router.post('/jobs/{jid}/cancel')
    def cancel(jid:str):
        row=job(jid)
        if row['state'] in ('queued','running'):
            with db() as con:con.execute("UPDATE video_jobs SET cancel=1,state=CASE WHEN state='queued' THEN 'canceled' ELSE state END,stage='正在取消',updated=? WHERE id=?",(time.time(),jid))
        return {'ok':True}
    @router.get('/jobs/{jid}/output')
    def output(jid:str,download:bool=False):
        from .asset_center import require_available
        with db() as con:require_available(con,'generated',jid)
        row=job(jid)
        if row['state']!='succeeded' or not row['output'] or not Path(row['output']).is_file():raise HTTPException(404,'视频尚未生成')
        image=json.loads(row['input']).get('kind')=='image'
        return FileResponse(row['output'],media_type='image/png' if image else 'video/mp4',filename=('赋格图片-'+jid[:8]+'.png' if image else '赋格视频-'+jid[:8]+'.mp4') if download else None,headers={'Cache-Control':'private, no-store'})
    return router

async def worker(root,db):
    def update(jid,**values):
        values['updated']=time.time()
        with db() as con:con.execute('UPDATE video_jobs SET '+','.join(k+'=?' for k in values)+' WHERE id=?',(*values.values(),jid))
    while True:
        from . import creative_agent
        creative_agent.tick(root,db)
        with db() as con:
            con.execute('BEGIN IMMEDIATE');row=con.execute("SELECT * FROM video_jobs WHERE state='queued' AND NOT EXISTS(SELECT 1 FROM jobs WHERE type='generate_yue2' AND state='running') ORDER BY created LIMIT 1").fetchone()
            if row:con.execute("UPDATE video_jobs SET state='running',stage='准备视频生成',updated=? WHERE id=?",(time.time(),row['id']))
        if not row:await asyncio.sleep(1);continue
        jid=row['id'];process=None
        try:
            data=json.loads(row['input'])
            if data.get('operation')=='agent_finish':
                from .agent_finish import execute
                await execute(root,db,jid,data,update,PROCESSES)
                continue
            if data.get('operation')=='digital_human':
                from .digital_human import execute
                try:await execute(root,db,jid,data,update,PROCESSES)
                except Exception as exc:update(jid,state='failed',stage='数字人生成失败',error=str(exc)[:400])
                continue
            if data.get('operation') in ('motion_controls','motion_finish'):
                from .motion_backend import execute
                try:await execute(root,db,jid,data,update,PROCESSES)
                except Exception as exc:update(jid,state='failed',stage='运动控制任务失败',error=str(exc)[:1200])
                continue
            if data.get('operation')=='spatial':
                from .spatial_backend import execute
                try:await execute(root,db,jid,data,update,PROCESSES)
                except Exception as exc:update(jid,state='failed',stage='白模渲染失败',error=str(exc)[:400])
                continue
            if data.get('operation')=='concat':
                from .canvas_concat import execute
                try:await execute(root,db,jid,data,update,PROCESSES)
                except Exception as exc:update(jid,state='failed',stage='拼接失败',error=str(exc)[:400])
                continue
            image=data.get('kind')=='image';cfg=image_backend.config_path() if image else config_path();config=json.loads(cfg.read_text());folder=root/'video'/'jobs'/jid;folder.mkdir(parents=True,exist_ok=True)
            request=folder/'request.json';destination=folder/('image.png' if image else 'video.mp4')
            payload={'prompt':data['compiled_prompt'],'first':data['first'],'last':data['last'],'references':data['reference_paths'],'output':str(destination),'ratio':data['ratio'],'resolution':data['resolution'],'duration':data['duration'],'seed':data['seed']}
            if data.get('resume_hd'):payload['resume_hd']=True
            if data.get('director_native'):payload.update(director_native=data['director_native'],director_cache=data['director_cache'])
            if image:payload.update(model=data['model'],engine=data['engine'],width=data['width'],height=data['height'])
            request.write_text(json.dumps(payload,ensure_ascii=False));request.chmod(0o600)
            python=config.get('h3_python',config['python']) if image and data['model']=='minimax-h3-image' else config['python']
            process=await asyncio.create_subprocess_exec(python,str(Path(__file__).with_name('image_bridge.py' if image else 'director_bridge.py' if data.get('operation')=='director' else 'h3_bridge.py')),str(request),stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE,env={**os.environ,('FUGUE_IMAGE_CONFIG' if image else 'FUGUE_H3_CONFIG'):str(cfg)},start_new_session=True)
            PROCESSES[jid]=process
            async def consume(stream,error=False):
                tail=[]
                while line:=await stream.readline():
                    text=line.decode(errors='replace').strip()
                    if error:tail=(tail+[text])[-15:]
                    else:
                        try:event=json.loads(text)
                        except ValueError:continue
                        if not isinstance(event,dict):continue
                        if event.get('stage'):
                            stage=event['stage']
                            labels={'regen_loading':'加载高清重生成模型','regen_sampling':'Open-H3 高清重生成','regen_encoding':'封装高清视频与原音轨','regen_first':'高清处理 · 第 1 / 2 段','regen_second':'高清处理 · 第 2 / 2 段'}
                            if image:labels.update(loading_model='加载图片模型',sampling='生成图片',decoding='解码图片',encoding='编码参考图')
                            label=labels.get(stage,STAGES.get(stage,'生成 768P 原片' if stage.startswith('draft_') else '模型正在处理'))
                            update(jid,stage=label,progress=max(0,min(99,int(event.get('percent') or 0))))
                return tail
            readers=[asyncio.create_task(consume(process.stdout)),asyncio.create_task(consume(process.stderr,True))]
            started=time.monotonic();canceled=False
            while process.returncode is None:
                with db() as con:cancel=con.execute('SELECT cancel FROM video_jobs WHERE id=?',(jid,)).fetchone()['cancel']
                if cancel or time.monotonic()-started>(18000 if data.get('resolution') in HD and not image else 7200):
                    canceled=bool(cancel);os.killpg(process.pid,signal.SIGTERM)
                    try:await asyncio.wait_for(process.wait(),15)
                    except asyncio.TimeoutError:os.killpg(process.pid,signal.SIGKILL);await process.wait()
                    break
                await asyncio.sleep(.5)
            await process.wait();results=await asyncio.gather(*readers)
            with db() as con:canceled=canceled or bool(con.execute('SELECT cancel FROM video_jobs WHERE id=?',(jid,)).fetchone()['cancel'])
            if canceled:update(jid,state='canceled',stage='已取消')
            elif process.returncode:
                logging.error('Generation failed job=%s exit=%s',jid,process.returncode)
                if not image and data.get('resolution') in HD and not data.get('operation'):
                    raise RuntimeError(generation_error(results[1],(folder/'draft-768p.mp4').is_file()))
                if any('out of memory' in line.lower() or 'batch_size to a large number' in line for line in results[1]):
                    raise RuntimeError(generation_error(results[1]))
                raise RuntimeError('生成失败，请查看服务日志。 '+next((line for line in reversed(results[1]) if line.strip()),'')[:300])
            elif not destination.is_file() or destination.stat().st_size<100:raise RuntimeError('H3 未返回有效视频')
            else:
                if image:
                    from PIL import Image
                    with Image.open(destination) as generated:
                        generated.load()
                        if generated.format!='PNG' or generated.size!=(data['width'],data['height']):raise RuntimeError('图片输出格式或尺寸不符合所选参数')
                    if data.get('commerce')=='main' and data.get('white_studio'):
                        from .product_layout import center_white_product
                        await asyncio.to_thread(center_white_product,destination)
                final_stage='生成完成'
                if data.get('director_native') and (folder/'director-summary.json').is_file():
                    if json.loads((folder/'director-summary.json').read_text()).get('awaiting_confirmation'):final_stage='一采已生成，等待确认精修'
                if data.get('director_native') or (not image and data.get('resolution') in HD):
                    import subprocess as metadata_subprocess,math
                    probe=await asyncio.to_thread(metadata_subprocess.run,['ffprobe','-v','error','-show_entries','stream=codec_type,width,height:format=duration','-of','json',str(destination)],capture_output=True,text=True,timeout=20)
                    if probe.returncode:raise RuntimeError('视频输出未通过媒体格式检查')
                    info=json.loads(probe.stdout);picture=next(s for s in info['streams'] if s['codec_type']=='video');width,height=picture['width'],picture['height'];factor=math.gcd(width,height)
                    if not data.get('director_native') and (width,height)!=dimensions(data['ratio'],data['resolution']):raise RuntimeError('高清输出实际尺寸与所选规格不符')
                    data.update(width=width,height=height,ratio=f'{width//factor}:{height//factor}',resolution=data['resolution'] if not data.get('director_native') else str(min(width,height))+'P',duration=float(info['format']['duration']) if data.get('director_native') else data['duration'],actual_duration=float(info['format']['duration']))
                    with db() as con:con.execute('UPDATE video_jobs SET input=? WHERE id=?',(json.dumps(data,ensure_ascii=False),jid))
                update(jid,state='succeeded',stage=final_stage,output=str(destination),progress=100)
        except asyncio.CancelledError:
            if process and process.returncode is None:
                with contextlib.suppress(ProcessLookupError):os.killpg(process.pid,signal.SIGTERM)
                try:await asyncio.wait_for(process.wait(),15)
                except asyncio.TimeoutError:
                    with contextlib.suppress(ProcessLookupError):os.killpg(process.pid,signal.SIGKILL)
            raise
        except Exception as exc:update(jid,state='failed',stage='生成失败',error=str(exc)[:400])
        finally:PROCESSES.pop(jid,None)
