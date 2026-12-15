"""Owned spatial projects, validated text planning and durable render jobs."""
import asyncio,json,os,shutil,signal,time,uuid
from pathlib import Path
from fastapi import HTTPException
from fastapi.responses import FileResponse
from pydantic import Field,ValidationError
from .spatial_scene import Scene,Strict,parts,procedural

def initialize(db):
    with db() as con:con.execute('CREATE TABLE IF NOT EXISTS spatial_scenes(canvas_id TEXT NOT NULL,node_id TEXT NOT NULL,user_id TEXT NOT NULL,version INTEGER NOT NULL DEFAULT 0,document TEXT NOT NULL,job_id TEXT,updated REAL NOT NULL,PRIMARY KEY(canvas_id,node_id))')
def blender_path():
    value=os.environ.get('FUGUE_BLENDER_BINARY') or shutil.which('blender')
    if not value:
        candidates=sorted(Path('/data/bld/ai-music/tools').glob('blender-*/blender'));value=str(candidates[-1]) if candidates else None
    return value if value and Path(value).is_file() else None
def local_planner():
    return os.environ.get('FUGUE_SPATIAL_LLM_URL',''),os.environ.get('FUGUE_SPATIAL_LLM_MODEL','')
class Save(Strict):
    version:int=Field(ge=0)
    scene:Scene
class Plan(Strict):
    prompt:str=Field(min_length=1,max_length=4000)
    mode:str=Field(default='template',pattern='^(template|ai)$')
class Render(Strict):
    version:int=Field(ge=0)
    request_id:str=Field(pattern=r'^[a-f0-9]{32}$')

def register(router,root,db,uid,canvas):
    def get(cid,nid,con):
        row=canvas(cid,con);document=json.loads(row['document'])
        if not any(n['id']==nid and n['kind']=='spatial' for n in document['nodes']):raise HTTPException(404,'空间预演节点不存在')
        row=con.execute('SELECT * FROM spatial_scenes WHERE canvas_id=? AND node_id=? AND user_id=?',(cid,nid,uid())).fetchone()
        if not row:
            scene=procedural('庭院中的人物走向池塘')
            con.execute('INSERT INTO spatial_scenes VALUES(?,?,?,?,?,?,?)',(cid,nid,uid(),0,scene.model_dump_json(),None,time.time()))
            row=con.execute('SELECT * FROM spatial_scenes WHERE canvas_id=? AND node_id=?',(cid,nid)).fetchone()
        return row
    @router.get('/canvases/{cid}/spatial/{nid}')
    def read(cid:str,nid:str):
        with db() as con:
            row=get(cid,nid,con);job=con.execute('SELECT id,state,stage,error,progress FROM video_jobs WHERE id=? AND user_id=?',(row['job_id'],uid())).fetchone()
            from . import lyrics_agent
            config=lyrics_agent.read_settings(root,uid())
            local=bool(all(local_planner()) or (os.environ.get('LYRICS_LOCAL_BASE_URL') and os.environ.get('LYRICS_LOCAL_MODEL')))
            return {'scene':json.loads(row['document']),'version':row['version'],'geometry':{kind:parts(kind) for kind in ['box','wall','door','tree','pond','person','cylinder']},'render_ready':bool(blender_path() and shutil.which('ffmpeg')),'ai_ready':local or (config.get('mode')!='local' and bool(config.get('api_key'))),'job':dict(job) if job else None}
    @router.put('/canvases/{cid}/spatial/{nid}')
    def save(cid:str,nid:str,body:Save):
        with db() as con:
            con.execute('BEGIN IMMEDIATE');row=get(cid,nid,con)
            if row['version']!=body.version:raise HTTPException(409,'场景已在其他窗口更新，请先导出本地场景后刷新')
            con.execute('UPDATE spatial_scenes SET version=version+1,document=?,updated=? WHERE canvas_id=? AND node_id=? AND user_id=?',(body.scene.model_dump_json(),time.time(),cid,nid,uid()))
        return {'version':body.version+1}
    @router.post('/canvases/{cid}/spatial/{nid}/plan')
    async def plan(cid:str,nid:str,body:Plan):
        with db() as con:get(cid,nid,con)
        if body.mode=='template':return {'scene':procedural(body.prompt).model_dump(),'source':'规则搭景 · 基础物件占位；请检查位置与动作'}
        from . import lyrics_agent
        user=uid()
        if user in lyrics_agent.active:raise HTTPException(409,'已有模型请求，请稍后重试')
        lyrics_agent.active.add(user)
        try:
            config=lyrics_agent.read_settings(root,user)
            if os.environ.get('LYRICS_LOCAL_BASE_URL') and os.environ.get('LYRICS_LOCAL_MODEL'):config={**config,'mode':'local'}
            schema=Scene.model_json_schema()
            messages=[{'role':'system','content':'你是白模空间预演规划师。只输出符合以下JSON Schema的场景JSON，不输出代码、路径、链接。右手Y向上，单位米，人物脚底位于position。所有物件用白模几何占位，最多16件。人物动作stand/walk/turn。路径点在全片时长内等速分段运动。摄影机用path和targets控制。门和树和人物的size默认1，box/wall/pond的size是实际米数。摄像机y必须大于0.5，避免人物被墙遮挡。'+json.dumps(schema,ensure_ascii=False)},{'role':'user','content':body.prompt}]
            base,model=local_planner()
            if base and model:
                import httpx
                try:
                    async with httpx.AsyncClient(timeout=150,trust_env=False) as client:
                        response=await client.post(base.rstrip('/')+'/chat/completions',json={'model':model,'messages':messages,'response_format':{'type':'json_object'},'max_tokens':6000,'temperature':.3,'chat_template_kwargs':{'enable_thinking':False}})
                    response.raise_for_status();result=response.json();choice=result['choices'][0]
                    if choice.get('finish_reason')!='stop':raise ValueError()
                    value=json.loads(choice['message']['content']);meta={'model':model}
                except (httpx.HTTPError,ValueError,KeyError,IndexError):raise HTTPException(502,'本地空间规划模型未就绪或输出不完整，当前场景未修改；可稍后重试或使用规则搭景') from None
            else:value,meta=await lyrics_agent.provider.complete(config,messages)
            try:scene=Scene.model_validate(value)
            except ValidationError:raise HTTPException(502,'模型返回了无效场景，当前场景未修改') from None
            # AI commonly confuses physical height with template scale and
            # hip-height with foot position. Keep ground templates canonical;
            # manual editor dimensions are never rewritten by this step.
            from .spatial_scene import Size
            for actor in scene.objects:
                if actor.kind in ('person','door','tree'):
                    actor.size=Size();actor.position.y=0
                    for point in actor.path:point.y=0
            return {'scene':scene.model_dump(),'source':meta.get('model','AI')+' · 人物/门/树已按标准白模尺寸落地；请检查构图后应用'}
        finally:lyrics_agent.active.discard(user)
    @router.post('/canvases/{cid}/spatial/{nid}/render',status_code=202)
    def render(cid:str,nid:str,body:Render):
        if not blender_path() or not shutil.which('ffmpeg'):raise HTTPException(503,'服务器尚未配置Blender和FFmpeg')
        with db() as con:
            con.execute('BEGIN IMMEDIATE');row=get(cid,nid,con)
            if row['version']!=body.version:raise HTTPException(409,'场景已改变，请保存后再渲染')
            key='spatial:'+uid()+':'+body.request_id
            old=con.execute("SELECT id FROM video_jobs WHERE user_id=? AND json_extract(input,'$.request_key')=?",(uid(),key)).fetchone()
            if old:return {'id':old['id']}
            if con.execute("SELECT 1 FROM video_jobs WHERE user_id=? AND state IN ('queued','running')",(uid(),)).fetchone():raise HTTPException(409,'已有媒体任务，请等待完成或取消')
            jid=uuid.uuid4().hex;now=time.time();scene=Scene.model_validate_json(row['document'])
            value={'kind':'video','operation':'spatial','model':'blender-whitebox','engine':'blender','prompt':scene.title,'ratio':scene.ratio,'resolution':scene.resolution,'duration':scene.duration,'seed':0,'references':[],'scene':scene.model_dump(),'canvas_id':cid,'node_id':nid,'scene_version':row['version'],'request_key':key}
            con.execute('INSERT INTO video_jobs(id,user_id,state,stage,input,output,error,created,updated,cancel,progress) VALUES(?,?,?,?,?,?,?,?,?,?,?)',(jid,uid(),'queued','等待白模渲染',json.dumps(value,ensure_ascii=False),None,None,now,now,0,0))
            con.execute('UPDATE spatial_scenes SET job_id=? WHERE canvas_id=? AND node_id=?',(jid,cid,nid))
        return {'id':jid}
    @router.get('/canvases/{cid}/spatial/{nid}/project')
    def project(cid:str,nid:str):
        with db() as con:
            row=get(cid,nid,con);job=con.execute("SELECT * FROM video_jobs WHERE id=? AND user_id=? AND state='succeeded'",(row['job_id'],uid())).fetchone()
        if not job:raise HTTPException(404,'请先完成一次渲染')
        path=Path(job['output']).with_name('scene.blend')
        if not path.is_file():raise HTTPException(404,'三维工程尚未生成')
        return FileResponse(path,filename='赋格白模场景.blend',headers={'Cache-Control':'private, no-store'})

async def execute(root,db,jid,data,update,registry):
    """Fixed script and validated JSON only; CPU rendering avoids model GPU contention."""
    scene=Scene.model_validate(data['scene']);folder=root/'video'/'jobs'/jid;folder.mkdir(parents=True,exist_ok=True)
    source=folder/'scene.json';source.write_text(scene.model_dump_json());source.chmod(0o600)
    (folder/'geometry.json').write_text(json.dumps({kind:parts(kind) for kind in ['box','wall','door','tree','pond','person','cylinder']}))
    frames=folder/'frames';frames.mkdir(exist_ok=True);total=scene.duration*scene.fps
    async def run(args,stage,timeout):
        p=await asyncio.create_subprocess_exec(*args,stdout=asyncio.subprocess.DEVNULL,stderr=asyncio.subprocess.PIPE,start_new_session=True);registry[jid]=p
        async def stderr_tail():
            tail=b''
            while chunk:=await p.stderr.read(8192):tail=(tail+chunk)[-2000:]
            return tail.decode(errors='replace')
        reader=asyncio.create_task(stderr_tail());started=time.monotonic()
        try:
            while p.returncode is None:
                with db() as con:cancel=con.execute('SELECT cancel FROM video_jobs WHERE id=?',(jid,)).fetchone()[0]
                if cancel or time.monotonic()-started>timeout:
                    if p.returncode is None:os.killpg(p.pid,signal.SIGTERM)
                    try:await asyncio.wait_for(p.wait(),10)
                    except asyncio.TimeoutError:
                        if p.returncode is None:os.killpg(p.pid,signal.SIGKILL)
                    await p.wait()
                    if cancel:raise InterruptedError('已取消')
                    raise RuntimeError('白模渲染超时，请降低分辨率或时长')
                count=len(list(frames.glob('*.png')));update(jid,stage=stage,progress=min(90,5+int(80*count/total)));await asyncio.sleep(.5)
            tail=await reader
            if p.returncode:raise RuntimeError('白模渲染失败：'+tail[-400:])
        finally:
            if p.returncode is None:
                os.killpg(p.pid,signal.SIGTERM)
                try:await asyncio.wait_for(p.wait(),10)
                except asyncio.TimeoutError:os.killpg(p.pid,signal.SIGKILL);await p.wait()
            if not reader.done():reader.cancel()
            await asyncio.gather(reader,return_exceptions=True);registry.pop(jid,None)
    try:
        binary=blender_path()
        if not binary:raise RuntimeError('Blender不可用')
        update(jid,stage='搭建白模场景',progress=2)
        await run([binary,'--background','--factory-startup','--disable-autoexec','--threads','4','--python-exit-code','1','--python',str(Path(__file__).with_name('spatial_render.py')),'--',str(source),str(folder)],'Blender渲染白模',1800)
        if len(list(frames.glob('*.png')))!=total:raise RuntimeError('渲染帧不完整，未导出视频')
        target=folder/'video.mp4'
        await run([shutil.which('ffmpeg'),'-y','-framerate',str(scene.fps),'-i',str(frames/'%05d.png'),'-c:v','libx264','-preset','fast','-crf','20','-threads','2','-pix_fmt','yuv420p','-movflags','+faststart',str(target)],'合成白模视频',120)
        if not target.exists() or target.stat().st_size<100:raise RuntimeError('视频导出失败')
        with db() as con:
            if con.execute('SELECT cancel FROM video_jobs WHERE id=?',(jid,)).fetchone()[0]:raise InterruptedError('已取消')
        update(jid,state='succeeded',stage='白模视频已完成',output=str(target),progress=100)
    except InterruptedError:update(jid,state='canceled',stage='已取消')
    finally:shutil.rmtree(frames,ignore_errors=True)
