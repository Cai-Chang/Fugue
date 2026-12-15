"""CPU video concatenation, queued with generated videos and exposed as an owned asset."""
import asyncio,contextlib,hashlib,json,os,shutil,signal,subprocess,time,uuid
from pathlib import Path
from typing import Literal
from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict,Field

class ConcatSettings(BaseModel):
    model_config=ConfigDict(extra='forbid')
    ratio:Literal['16:9','9:16','1:1','4:3','3:4']='16:9'
    resolution:Literal['720P','1080P']='720P'
    fps:Literal[24,25,30]=30
    audio:Literal['keep','mute']='keep'

def initialize(db):
    with db() as con:con.execute('''CREATE TABLE IF NOT EXISTS canvas_concat_runs(
      id TEXT PRIMARY KEY,user_id TEXT NOT NULL,canvas_id TEXT NOT NULL,node_id TEXT NOT NULL,
      source_version INTEGER NOT NULL,job_id TEXT NOT NULL,request_id TEXT NOT NULL,
      fingerprint TEXT NOT NULL,snapshot TEXT NOT NULL,created REAL NOT NULL,UNIQUE(user_id,request_id))''')

def compile_concat(document,node_id):
    by={n['id']:n for n in document['nodes']};target=by.get(node_id)
    if not target or target['kind']!='video_concat':raise HTTPException(422,'请选择片段拼接节点')
    sources={}
    for edge in document.get('edges',[]):
        if edge['target']!=node_id:continue
        n=by[edge['source']]
        if n['kind'] not in ('video','video_generator','video_concat','motion_finish'):raise HTTPException(422,'片段拼接只接收视频节点')
        if not n.get('resource'):raise HTTPException(422,'上游视频尚未完成，请先生成或选择视频')
        sources['node:'+n['id']]={'key':n['resource'],'name':n.get('text','')[:80] or '视频片段','source_node':n['id']}
    for a in target.get('concat_assets',[]):sources['asset:'+a['key']]={'key':a['key'],'name':a['name'],'source_node':None}
    order=target.get('concat_order',[])
    if len(order)!=len(set(order)):raise HTTPException(422,'片段排序项重复')
    if any(k not in sources for k in order):raise HTTPException(422,'排序包含已断开或移除的片段，请更新输入列表')
    ordered=order+[key for key in sources if key not in order]
    if not 2<=len(ordered)<=40:raise HTTPException(422,'拼接需要2—40个视频片段')
    value={'clips':[sources[k]|{'token':k} for k in ordered],'settings':ConcatSettings.model_validate(target.get('concat_settings') or {}).model_dump(),'title':target.get('text','').strip()[:100] or '分镜拼接成片'}
    value['fingerprint']=hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
    return value

class RunConcat(BaseModel):
    version:int=Field(ge=0)
    node_id:str=Field(pattern=r'^[a-zA-Z0-9_-]{1,64}$')
    request_id:str=Field(pattern=r'^[a-zA-Z0-9_-]{16,64}$')

def binaries():
    return (shutil.which(os.environ.get('FFMPEG_BINARY','ffmpeg')),shutil.which(os.environ.get('FFPROBE_BINARY','ffprobe')))

def register(router,root,db,uid,canvas,resolve,public):
    def result(row,con):
        job=con.execute('SELECT * FROM video_jobs WHERE id=? AND user_id=?',(row['job_id'],uid())).fetchone()
        if not job:raise HTTPException(404,'拼接任务不存在')
        asset=None
        if job['state']=='succeeded':
            try:asset=public(resolve('generated:'+job['id'],con))
            except HTTPException:pass
        try:stale=compile_concat(json.loads(canvas(row['canvas_id'],con)['document']),row['node_id'])['fingerprint']!=row['fingerprint']
        except HTTPException:stale=True
        return {'id':row['id'],'node_id':row['node_id'],'job_id':row['job_id'],'state':job['state'],'stage':job['stage'],'progress':job['progress'],'error':job['error'],'asset':asset,'stale':stale}
    @router.post('/canvases/{cid}/concat-runs',status_code=202)
    def run(cid:str,body:RunConcat):
        with db() as con:
            con.execute('BEGIN IMMEDIATE');saved=canvas(cid,con)
            old=con.execute('SELECT * FROM canvas_concat_runs WHERE user_id=? AND request_id=?',(uid(),body.request_id)).fetchone()
            if old:
                if (old['canvas_id'],old['node_id'],old['source_version'])!=(cid,body.node_id,body.version):raise HTTPException(409,'提交编号已用于其他输入')
                return result(old,con)
            if saved['version']!=body.version:raise HTTPException(409,'画布已更新，请保存后重新提交')
            if not all(binaries()):raise HTTPException(503,'服务器尚未安装FFmpeg/FFprobe，暂不能拼接')
            if con.execute("SELECT 1 FROM video_jobs WHERE user_id=? AND state IN ('queued','running')",(uid(),)).fetchone():raise HTTPException(409,'已有图片、视频或拼接任务在处理，请等待或取消')
            value=compile_concat(json.loads(saved['document']),body.node_id);clips=[];total=0
            for clip in value['clips']:
                source=resolve(clip['key'],con);path=Path(source['path']).resolve()
                if source['kind']!='video' or not path.is_relative_to(root.resolve()):raise HTTPException(422,'只能使用自己的有效视频文件')
                total+=path.stat().st_size;clips.append({'path':str(path),'name':source['name'],'key':clip['key']})
            if total>4*1024**3:raise HTTPException(422,'单次拼接输入总量不能超过4GB')
            jid=uuid.uuid4().hex;rid=uuid.uuid4().hex;now=time.time()
            data={'kind':'video','operation':'concat','model':'ffmpeg-concat','engine':'ffmpeg','prompt':value['title'],'ratio':value['settings']['ratio'],'resolution':value['settings']['resolution'],'duration':0,'seed':0,'references':[],'concat_clips':clips,'concat_settings':value['settings'],'canvas_workflow':{'canvas_id':cid,'node_id':body.node_id,'run_id':rid,'version':body.version,'fingerprint':value['fingerprint']}}
            con.execute('INSERT INTO video_jobs(id,user_id,state,stage,input,created,updated) VALUES(?,?,?,?,?,?,?)',(jid,uid(),'queued','等待视频拼接',json.dumps(data,ensure_ascii=False),now,now))
            con.execute('INSERT INTO canvas_concat_runs VALUES(?,?,?,?,?,?,?,?,?,?)',(rid,uid(),cid,body.node_id,body.version,jid,body.request_id,value['fingerprint'],json.dumps(value,ensure_ascii=False),now))
            return result(con.execute('SELECT * FROM canvas_concat_runs WHERE id=?',(rid,)).fetchone(),con)
    @router.get('/canvases/{cid}/concat-runs')
    def listing(cid:str):
        with db() as con:
            canvas(cid,con);return {'items':[result(r,con) for r in con.execute('SELECT * FROM canvas_concat_runs WHERE canvas_id=? AND user_id=? ORDER BY created DESC LIMIT 100',(cid,uid()))]}
    @router.get('/canvases/{cid}/concat-runs/{rid}')
    def status(cid:str,rid:str):
        with db() as con:
            canvas(cid,con);row=con.execute('SELECT * FROM canvas_concat_runs WHERE id=? AND canvas_id=? AND user_id=?',(rid,cid,uid())).fetchone()
            if not row:raise HTTPException(404,'拼接任务不存在或无权访问')
            return result(row,con)

class Canceled(Exception):pass

def probe(path,binary):
    try:
        r=subprocess.run([binary,'-v','error','-show_streams','-show_format','-of','json',str(path)],capture_output=True,timeout=15,check=True)
        value=json.loads(r.stdout);stream=next(s for s in value['streams'] if s['codec_type']=='video');duration=float(value['format'].get('duration') or stream.get('duration') or 0)
        if not .05<duration<=1800 or not 0<int(stream['width'])<=16384 or not 0<int(stream['height'])<=16384:raise ValueError()
        return {'duration':duration,'audio':any(s['codec_type']=='audio' for s in value['streams']),'width':int(stream['width']),'height':int(stream['height'])}
    except (OSError,ValueError,KeyError,StopIteration,subprocess.SubprocessError):raise RuntimeError('无法读取视频信息，或片段时长/尺寸超出范围') from None

async def execute(root,db,jid,data,update,registry):
    ffmpeg,ffprobe=binaries()
    if not ffmpeg or not ffprobe:raise RuntimeError('服务器缺少FFmpeg或FFprobe')
    folder=root/'video/jobs'/jid;folder.mkdir(parents=True,exist_ok=True);temporary=folder/'merged.tmp.mp4';destination=folder/'video.mp4';created=[]
    def check():
        with db() as con:cancel=con.execute('SELECT cancel FROM video_jobs WHERE id=?',(jid,)).fetchone()
        if not cancel or cancel['cancel']:raise Canceled()
    async def kill(p):
        if p.returncode is not None:return
        with contextlib.suppress(ProcessLookupError):
            p.terminate() if os.name=='nt' else os.killpg(p.pid,signal.SIGTERM)
        try:await asyncio.wait_for(p.wait(),10)
        except asyncio.TimeoutError:
            with contextlib.suppress(ProcessLookupError):p.kill() if os.name=='nt' else os.killpg(p.pid,signal.SIGKILL)
            await p.wait()
    async def run(args,stage,base,span,duration):
        check();p=await asyncio.create_subprocess_exec(ffmpeg,'-nostdin','-hide_banner','-v','error','-y',*args,'-progress','pipe:1','-nostats',stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE,start_new_session=os.name!='nt');registry[jid]=p
        async def progress():
            while line:=await p.stdout.readline():
                text=line.decode(errors='replace').strip()
                if text.startswith('out_time_us='):
                    try:portion=min(1,max(0,float(text.split('=',1)[1])/1e6/max(.1,duration)));update(jid,stage=stage,progress=min(98,int(base+span*portion)))
                    except ValueError:pass
        readers=[asyncio.create_task(progress()),asyncio.create_task(p.stderr.read())];start=time.monotonic()
        try:
            while p.returncode is None:
                check()
                if time.monotonic()-start>1800:raise RuntimeError('拼接处理超时，请减少片段后重试')
                await asyncio.sleep(.2)
            await p.wait();await asyncio.gather(*readers)
            if p.returncode:raise RuntimeError('视频编码或拼接失败，请检查输入片段')
            check()
        finally:
            await kill(p)
            for r in readers:
                if not r.done():r.cancel()
            await asyncio.gather(*readers,return_exceptions=True);registry.pop(jid,None)
    try:
        settings=ConcatSettings.model_validate(data['concat_settings']);metadata=[]
        for i,clip in enumerate(data['concat_clips']):
            check();path=Path(clip['path']).resolve()
            if not path.is_relative_to(root.resolve()) or not path.is_file():raise RuntimeError('输入片段已移除，未执行拼接')
            update(jid,stage=f'检查片段 {i+1}/{len(data["concat_clips"])}',progress=2)
            metadata.append(await asyncio.to_thread(probe,path,ffprobe))
        total=sum(m['duration'] for m in metadata)
        if total>1800:raise RuntimeError('单次拼接总时长不能超过30分钟')
        short=720 if settings.resolution=='720P' else 1080;a,b=map(int,settings.ratio.split(':'));w,h=(round(short*a/b/2)*2,short) if a>=b else (short,round(short*b/a/2)*2)
        count=len(metadata)
        for i,(clip,meta) in enumerate(zip(data['concat_clips'],metadata)):
            target=folder/f'segment-{i:03d}.mp4';created.append(target);args=['-i',clip['path']]
            if settings.audio=='keep' and not meta['audio']:args+=['-f','lavfi','-i','anullsrc=channel_layout=stereo:sample_rate=48000']
            args+=['-map','0:v:0','-vf',f'scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,setpts=PTS-STARTPTS,fps={settings.fps},format=yuv420p','-c:v','libx264','-preset','veryfast','-crf','20','-threads','2','-filter_threads','1']
            if settings.audio=='keep':args+=['-map','0:a:0' if meta['audio'] else '1:a:0','-af','asetpts=PTS-STARTPTS,aresample=48000,apad','-c:a','aac','-b:a','192k','-ar','48000','-ac','2','-shortest']
            else:args+=['-an']
            args+=['-t',str(meta['duration']),'-movflags','+faststart',str(target)]
            await run(args,f'统一格式 {i+1}/{count}',5+85*i/count,85/count,meta['duration'])
        manifest=folder/'segments.txt';created.append(manifest);manifest.write_text(''.join(f"file 'segment-{i:03d}.mp4'\n" for i in range(count)),encoding='utf-8')
        await run(['-f','concat','-safe','1','-i',str(manifest),'-c','copy','-movflags','+faststart',str(temporary)],'合并并封装MP4',90,8,total)
        check();actual=await asyncio.to_thread(probe,temporary,ffprobe)
        if actual['width']!=w or actual['height']!=h or abs(actual['duration']-total)>max(1,total*.05):raise RuntimeError('拼接输出校验未通过，未发布成品')
        check();data['duration']=round(actual['duration'],3);data['width']=w;data['height']=h
        with db() as con:con.execute('UPDATE video_jobs SET input=? WHERE id=?',(json.dumps(data,ensure_ascii=False),jid))
        os.replace(temporary,destination);update(jid,state='succeeded',stage='拼接完成',progress=100,output=str(destination))
    except Canceled:update(jid,state='canceled',stage='拼接已取消')
    finally:
        temporary.unlink(missing_ok=True)
        for p in created:p.unlink(missing_ok=True)
