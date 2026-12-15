"""Whitebox-to-final workflow: owned scene snapshots and explicit depth control."""
import asyncio,hashlib,json,math,os,shutil,signal,time,uuid,zipfile
from pathlib import Path
from typing import Literal
from fastapi import HTTPException
from fastapi.responses import FileResponse
from pydantic import Field
from .spatial_scene import Strict,Scene,parts,pose,interpolate

class Binding(Strict):
    key:str=Field(pattern=r'^(upload|reference|generated):[a-f0-9]{32}$')
    role:Literal['character','face','environment','style']='character'
    actor_id:str|None=Field(default=None,pattern=r'^[a-zA-Z0-9_-]{1,48}$')
class MotionSettings(Strict):
    mode:Literal['depth','pose','canny','lines','duo','camera']='depth'
    quality:Literal["auto","480P","720P"]="auto"
    strength:float=Field(default=1,ge=.1,le=2)
    seed:int=Field(default=42,ge=0,le=2147483647)
    depth_far:float=Field(default=40,ge=5,le=100)
class Submit(Strict):
    version:int=Field(ge=0)
    node_id:str=Field(pattern=r'^[a-zA-Z0-9_-]{1,64}$')
    request_id:str=Field(pattern=r'^[a-f0-9]{32}$')
    control_id:str|None=Field(default=None,pattern=r'^[a-f0-9]{32}$')

def initialize(db):
    with db() as con:con.execute('CREATE TABLE IF NOT EXISTS motion_runs(id TEXT PRIMARY KEY,user_id TEXT NOT NULL,canvas_id TEXT NOT NULL,node_id TEXT NOT NULL,job_id TEXT NOT NULL,phase TEXT NOT NULL,request_id TEXT NOT NULL,created REAL NOT NULL,UNIQUE(user_id,request_id))')
def image_config():
    p=Path(os.environ.get('FUGUE_IMAGE_CONFIG','/nonexistent'))
    return json.loads(p.read_text()) if p.is_file() else {}
def ready():
    cfg=image_config();root=Path(cfg.get('comfy_root','/nonexistent'))
    return bool((root/'models/model_patches/minimax_h3_fun_controlnet_union_pruned_int8_convrot.safetensors').is_file() and (root/'comfy_extras/nodes_minimax_h3.py').is_file() and cfg.get('h3_python'))

def camera_ready():
    root=Path(image_config().get('comfy_root','/nonexistent'))
    return all((root/name).is_file() for name in ('custom_nodes/fugue_camera.py','models/diffusion_models/wan2.1_fun_camera_v1.1_1.3B_bf16.safetensors','models/vae/wan_2.1_vae.safetensors','models/clip_vision/clip_vision_h.safetensors','models/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors'))

def dimensions(ratio,quality):
    a,b=map(int,ratio.split(':'))
    short=int(quality[:-1])
    ow,oh=(round(short*a/b/2)*2,short) if a>=b else (short,round(short*b/a/2)*2)
    return ow,oh,math.ceil(ow/32)*32,math.ceil(oh/32)*32

def camera_script(scene,actor):
    shots=[]
    for frame in range(scene.duration*24):
        u=frame/(scene.duration*24-1)
        camera=interpolate(scene.camera.path,u)
        at,yaw,_=pose(actor,u,scene.duration)
        dx,dz=camera['x']-at['x'],camera['z']-at['z']
        distance=math.hypot(dx,dz)
        facing=(dx*math.sin(yaw)+dz*math.cos(yaw))/max(distance,1e-6)
        view='俯视' if camera['y']-at['y']-1.7*actor.size.y>distance else '背面' if facing<-.55 else '正面' if facing>.55 else '侧面'
        if not shots or shots[-1][1]!=view:
            shots.append((frame/24,view))
    return actor.name+'的连续机位变化（人物朝向跟随白模，背面不露正脸）'+'，'.join(f'{t:.1f}秒起拍摄{v}' for t,v in shots[:24])

def compile_source(document,nid,con,user):
    by={n['id']:n for n in document['nodes']};node=by.get(nid)
    if not node or node['kind']!='motion_finish':raise HTTPException(422,'请选择白模转成片节点')
    sources=[by[e['source']] for e in document.get('edges',[]) if e['target']==nid and by[e['source']]['kind']=='spatial']
    if len(sources)!=1:raise HTTPException(422,'请连接且只连接一个空间预演节点')
    row=con.execute('SELECT * FROM spatial_scenes WHERE canvas_id=? AND node_id=? AND user_id=?',(document['_cid'],sources[0]['id'],user)).fetchone()
    if not row:raise HTTPException(422,'请先进入空间预演并保存场景')
    scene=Scene.model_validate_json(row['document'])
    render=con.execute("SELECT input FROM video_jobs WHERE id=? AND user_id=? AND state='succeeded'",(row['job_id'],user)).fetchone()
    if not render or json.loads(render['input']).get('scene_version')!=row['version']:raise HTTPException(409,'请先在空间预演中完成当前已保存场景的白模渲染')
    if not 5<=scene.duration<=15:raise HTTPException(422,'当前H3控制生成支持5—15秒，请在三维工作室调整时长')
    settings=MotionSettings.model_validate(node.get('motion_settings') or {}).model_dump()
    if settings['quality']=='auto':settings['quality']=scene.resolution
    if settings['mode']=='camera':settings['quality']='480P'
    if settings['mode'] in ('pose','duo') and not any(o.kind=='person' for o in scene.objects):
        raise HTTPException(422,'骨骼控制需要场景中至少一名人物')
    prompts=[by[e['source']].get('text','') for e in document.get('edges',[]) if e['target']==nid and by[e['source']]['kind'] in ('note','style')]
    texts=list(dict.fromkeys(t.strip() for t in [*prompts,node.get('text','')] if t.strip()))
    prompt='\n'.join(t for t in texts if not (len(t)>=40 and any(other!=t and other.startswith(t) for other in texts))).strip()
    if len(prompt)>6000:raise HTTPException(422,'合并提示词不能超过6000字')
    fingerprint=hashlib.sha256(json.dumps({'depth_version':3,'mode':settings['mode'],'scene':scene.model_dump(),'quality':settings['quality'],'depth_far':settings['depth_far']},sort_keys=True).encode()).hexdigest()
    return node,scene,settings,prompt,fingerprint,sources[0]['id']

async def execute(root,db,jid,data,update,registry):
    folder=root/'video'/'jobs'/jid;folder.mkdir(parents=True,exist_ok=True);finished=False
    async def run(args,stage,total=1,timeout=2400):
        process=await asyncio.create_subprocess_exec(*args,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE,start_new_session=True);registry[jid]=process
        async def consume(stream,events=False):
            tail=b''
            while line:=await stream.readline():
                tail=(tail+line)[-4000:]
                if events:
                    try:
                        event=json.loads(line)
                        if event.get('stage'):update(jid,stage=event['stage'],progress=min(95,int(event.get('percent',0))))
                    except (ValueError,TypeError):pass
            return tail.decode(errors='replace')
        readers=[asyncio.create_task(consume(process.stdout,True)),asyncio.create_task(consume(process.stderr))];started=time.monotonic()
        try:
            while process.returncode is None:
                with db() as con:cancel=con.execute('SELECT cancel FROM video_jobs WHERE id=?',(jid,)).fetchone()[0]
                if cancel or time.monotonic()-started>timeout:
                    if process.returncode is None:os.killpg(process.pid,signal.SIGTERM)
                    try:await asyncio.wait_for(process.wait(),15)
                    except asyncio.TimeoutError:os.killpg(process.pid,signal.SIGKILL);await process.wait()
                    if cancel:raise InterruptedError('已取消')
                    raise RuntimeError('处理超时，请减少场景复杂度或时长')
                if stage:update(jid,stage=stage,progress=min(90,5+int(80*len(list((folder/'frames').glob('*.png')))/total)))
                await asyncio.sleep(.5)
            tails=await asyncio.gather(*readers)
            if process.returncode:raise RuntimeError('处理失败：'+(tails[1] or tails[0])[-1000:])
        finally:
            if process.returncode is None:
                os.killpg(process.pid,signal.SIGTERM)
                try:await asyncio.wait_for(process.wait(),15)
                except asyncio.TimeoutError:os.killpg(process.pid,signal.SIGKILL);await process.wait()
            for reader in readers:
                if not reader.done():reader.cancel()
            await asyncio.gather(*readers,return_exceptions=True);registry.pop(jid,None)
    try:
        if data['operation']=='motion_controls':
            from .spatial_backend import blender_path
            scene=Scene.model_validate(data['scene']);scene.fps=24
            ow,oh,w,h=dimensions(scene.ratio,data['resolution'])
            count=scene.duration*24;model_count=count+(5-count%17)%17
            # Native canvas is a center crop extension of the user's camera.
            scene.camera.fov=math.degrees(2*math.atan(math.tan(math.radians(scene.camera.fov)/2)*h/oh))
            mode=data['settings'].get('mode','depth')
            source=folder/'scene.json';source.write_text(scene.model_dump_json());(folder/'geometry.json').write_text(json.dumps({k:parts(k) for k in ['box','wall','door','tree','pond','person','cylinder']}))
            (folder/'frames').mkdir(exist_ok=True)
            await run([blender_path(),'--background','--factory-startup','--disable-autoexec','--threads','4','--python-exit-code','1','--python',str(Path(__file__).with_name('spatial_render.py')),'--',str(source),str(folder),'--depth',str(data['settings']['depth_far']),str(w),str(h)]+(['--architecture'] if mode=='lines' else []),'Blender 导出场景与相机轨迹',count)
            if mode=='duo':
                aux=folder/'aux'
                shutil.copytree(folder/'frames',aux/'frames',dirs_exist_ok=True)
                shutil.copy2(folder/'trajectory.jsonl',aux)
                await run([image_config()['h3_python'],str(Path(__file__).with_name('motion_maps.py')),str(aux),'pose'],'提取骨骼',count)
                for i in range(count+1,model_count+1):shutil.copy2(aux/'frames'/f'{count:05d}.png',aux/'frames'/f'{i:05d}.png')
            if mode in ('pose','canny','lines'):
                await run([image_config()['h3_python'],str(Path(__file__).with_name('motion_maps.py')),str(folder),mode],'提取逐帧控制图',count)
            frames=sorted((folder/'frames').glob('*.png'))
            if len(frames)!=count:raise RuntimeError('深度帧不完整')
            for i in range(count+1,model_count+1):shutil.copy2(frames[-1],folder/'frames'/f'{i:05d}.png')
            frames=sorted((folder/'frames').glob('*.png'))
            manifest={'format':'fugue-depth-v1','control':mode,'fov':scene.camera.fov,'fps':24,'duration':scene.duration,'output_frames':count,'model_frames':model_count,'tail_hold_frames':model_count-count,'width':w,'height':h,'output_width':ow,'output_height':oh,'depth_near':0,'depth_far':data['settings']['depth_far'],'encoding':'rational_view_z_4m_v2' if mode in ('depth','camera') else mode,'fingerprint':data['fingerprint'],'source_node_id':data['source_node_id'],'scene_version':data['scene_version'],'actors':[{'id':o.id,'name':o.name,'kind':o.kind} for o in scene.objects],'frames':[{'name':p.name,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in frames]}
            if mode=='duo':
                for item in manifest['frames']:item['pose_sha256']=hashlib.sha256((aux/'frames'/item['name']).read_bytes()).hexdigest()
            manifest['trajectory_sha256']=hashlib.sha256((folder/'trajectory.jsonl').read_bytes()).hexdigest()
            (folder/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False));
            await run([shutil.which('ffmpeg'),'-y','-loglevel','error','-framerate','24','-i',str(folder/'frames/%05d.png'),'-frames:v',str(count),'-vf',f'crop={ow}:{oh}:(iw-ow)/2:(ih-oh)/2','-c:v','libx264','-crf','16','-threads','2','-pix_fmt','yuv420p','-movflags','+faststart',str(folder/'video.mp4')],'封装控制预览',model_count,120)
            with zipfile.ZipFile(folder/'controls.zip','w',zipfile.ZIP_DEFLATED) as archive:
                archive.write(folder/'trajectory.jsonl','trajectory.jsonl')
                archive.write(folder/'manifest.json','manifest.json')
                if mode=='duo':
                    for path in frames:archive.write(aux/'frames'/path.name,'pose/'+path.name)
                for path in frames:archive.write(path,mode+'/'+path.name)
        else:
            cfg=image_config();request=folder/'request.json';request.write_text(json.dumps(data,ensure_ascii=False));request.chmod(0o600)
            h3cfg=json.loads(Path(os.environ['FUGUE_H3_CONFIG']).read_text())
            await run([h3cfg['python'],str(Path(__file__).with_name('motion_bridge.py')),str(request),str(folder)],None,timeout=7200)
        with db() as con:
            if con.execute('SELECT cancel FROM video_jobs WHERE id=?',(jid,)).fetchone()[0]:raise InterruptedError('已取消')
        target=folder/'video.mp4'
        if not target.is_file() or target.stat().st_size<100:raise RuntimeError('未生成有效视频')
        update(jid,state='succeeded',stage='控制预览完成' if data['operation']=='motion_controls' else '白模转成片完成',output=str(target),progress=100)
        finished=True
    except InterruptedError:update(jid,state='canceled',stage='已取消')
    finally:
        if data['operation']=='motion_finish' or not finished:shutil.rmtree(folder/'frames',ignore_errors=True)
        if not finished:
            shutil.rmtree(folder/'aux',ignore_errors=True)
            for name in ['video.mp4','manifest.json','controls.zip']:(folder/name).unlink(missing_ok=True)

def register(router,root,db,uid,canvas,resolve,public):
    def task(jid,con):
        row=con.execute('SELECT * FROM video_jobs WHERE id=? AND user_id=?',(jid,uid())).fetchone()
        if not row:raise HTTPException(404,'任务不存在')
        value=json.loads(row['input'])
        if value.get('operation') not in ('motion_controls','motion_finish'):raise HTTPException(404,'任务类型不符')
        return row,value
    @router.get('/motion-capabilities')
    def capabilities():return {'ready':ready(),'camera_ready':camera_ready(),'model':'H3 INT8 + Fun ControlNet Union INT8','controls':['depth','pose','canny','lines','duo','camera'],'fps':24,'duration_min':5,'duration_max':15,'resolution':'480P','resolutions':['480P','720P'],'binding':'semantic'}
    @router.get('/canvases/{cid}/motion-runs')
    def runs(cid:str):
        with db() as con:
            canvas(cid,con);items=[]
            for r in con.execute('SELECT * FROM motion_runs WHERE canvas_id=? AND user_id=? ORDER BY created DESC',(cid,uid())):
                job,value=task(r['job_id'],con)
                asset=None
                if job['state']=='succeeded':
                    try:asset=public(resolve('generated:'+job['id'],con))
                    except HTTPException:pass
                items.append(dict(r)|{'mode':value['settings'].get('mode','depth'),'seed':value['seed'],'comparison':value.get('comparison')}|{k:job[k] for k in ['state','stage','error','progress']}|{'depth_version':value.get('depth_version',1),'resolution':value['resolution'],'depth_far':value['settings']['depth_far'],'fingerprint':value['fingerprint'],'scene_version':value['scene_version'],'asset':asset})
            return {'items':items}
    def submit(cid,body,phase):
        if not ready():raise HTTPException(503,'H3深度控制权重或运行环境未就绪，未提交普通视频生成')
        with db() as con:
            con.execute('BEGIN IMMEDIATE');row=canvas(cid,con)
            old=con.execute('SELECT job_id FROM motion_runs WHERE user_id=? AND request_id=? AND canvas_id=? AND node_id=? AND phase=?',(uid(),body.request_id,cid,body.node_id,phase)).fetchone()
            if old:return {'id':old['job_id']}
            if row['version']!=body.version:raise HTTPException(409,'画布已更新，请保存后重试')
            document=json.loads(row['document'])|{'_cid':cid};node,scene,settings,prompt,fingerprint,source=compile_source(document,body.node_id,con,uid())
            if settings['mode']=='camera' and not camera_ready():raise HTTPException(503,'Wan 相机模型尚未就绪')
            refs=[];compiled=prompt
            if phase=='motion_finish':
                if not prompt:raise HTTPException(422,'请填写成片提示词')
                if not body.control_id:raise HTTPException(422,'请先生成并选用控制预览')
                control,control_input=task(body.control_id,con)
                from .asset_center import require_available
                require_available(con,'generated',body.control_id)
                if control_input['operation']!='motion_controls' or control['state']!='succeeded' or control_input.get('canvas_id')!=cid or control_input.get('node_id')!=body.node_id:raise HTTPException(422,'控制预览不属于当前节点或尚未完成')
                if control_input['fingerprint']!=fingerprint:raise HTTPException(409,'白模场景或控制参数已改变，请重新生成控制预览')
                manifest=Path(control['output']).with_name('manifest.json')
                if not manifest.is_file():raise HTTPException(422,'控制序列已移除，请重新生成')
                people={o.id:o for o in scene.objects if o.kind=='person'}
                bindings=[Binding.model_validate(b) for b in node.get('motion_refs',[])]
                if settings['mode']=='camera' and (len(bindings)!=1 or bindings[0].role!='environment'):raise HTTPException(422,'Wan 相机模式请仅绑定一张场景首帧图')
                wired={document_node.get('resource') for e in document.get('edges',[]) if e['target']==body.node_id for document_node in document['nodes'] if document_node['id']==e['source'] and document_node['kind'] in ('image','image_generator')}
                if wired-{b.key for b in bindings}:raise HTTPException(422,'请打开节点配置，确认连线参考图的用途和人物绑定')
                if not bindings:raise HTTPException(422,'请至少添加一张人物、场景或风格参考图')
                if len({b.key for b in bindings})!=len(bindings):raise HTTPException(422,'参考图重复')
                descriptions=[]
                for i,b in enumerate(bindings,1):
                    item=resolve(b.key,con)
                    if item['kind']!='image':raise HTTPException(422,'外观参考必须是图片')
                    if b.role in ('character','face') and b.actor_id not in people:raise HTTPException(422,'人物绑定已失效，请重新选择白模人物')
                    refs.append({'key':b.key,'role':b.role,'actor_id':b.actor_id,'path':item['path']})
                    if b.role in ('character','face'):
                        actor=people[b.actor_id]
                        usage='五官、脸型和皮肤细节，面部可见时保持清晰自然、跨帧一致' if b.role=='face' else '人物身份、服饰与发型'
                        descriptions.append(f'<Picture {i}> 仅参考{actor.name}的{usage}，不复制参考图的机位、构图或多视图排版。')
                    else:descriptions.append(f'<Picture {i}> 为'+('场景的建筑外观、路面材质、光照与环境，保留控制序列的透视和布局，仅作场景' if b.role=='environment' else '视觉风格')+'参考。')
                for aid in dict.fromkeys(b.actor_id for b in bindings if b.role in ('character','face')):
                    descriptions.append(camera_script(scene,people[aid]))
                if any(o.kind=='wall' for o in scene.objects):
                    descriptions.append('墙体保持静止、平直，墙脚与地面交线按透视连续移动。墙面纹理只附着在墙上，地面及人物材质独立，镜头转动时保持同一空间结构。')
                compiled=prompt+'\n'+'\n'.join(descriptions)+'\n遵循控制序列的镜头运动、人物位置和运动节奏，将占位几何体替换为提示词中的真实人物与场景，不要生成白模。'
            if con.execute("SELECT 1 FROM video_jobs WHERE user_id=? AND state IN ('queued','running')",(uid(),)).fetchone():raise HTTPException(409,'已有媒体任务，请等待完成或取消')
            jid=uuid.uuid4().hex;now=time.time();scene_row=con.execute('SELECT version FROM spatial_scenes WHERE canvas_id=? AND node_id=?',(cid,source)).fetchone()
            if phase=='motion_finish':
                snapshot=root/'video'/'jobs'/jid;snapshot.mkdir(parents=True,exist_ok=True)
                try:
                    for i,ref in enumerate(refs):
                        target=snapshot/f'reference-{i}.png';shutil.copy2(ref['path'],target);target.chmod(0o600);ref['path']=str(target)
                    control_snapshot=snapshot/'controls';control_snapshot.mkdir();shutil.copy2(manifest,control_snapshot/'manifest.json');shutil.copytree(manifest.parent/'frames',control_snapshot/'frames')
                    if settings['mode']=='duo':shutil.copytree(manifest.parent/'aux/frames',control_snapshot/'aux/frames')
                    if (manifest.parent/'trajectory.jsonl').exists():shutil.copy2(manifest.parent/'trajectory.jsonl',control_snapshot/'trajectory.jsonl')
                    manifest=control_snapshot/'manifest.json'
                except Exception:
                    shutil.rmtree(snapshot,ignore_errors=True);raise
            value={'kind':'video','operation':phase,'depth_version':3,'mode':settings['mode'],'model':'wan-camera' if settings['mode']=='camera' else 'h3-depth-control','prompt':prompt or '控制预览','compiled_prompt':compiled,'ratio':scene.ratio,'resolution':settings['quality'],'duration':scene.duration,'seed':settings['seed'],'references':[],'motion_refs':refs,'scene':scene.model_dump(),'settings':settings,'fingerprint':fingerprint,'canvas_id':cid,'node_id':body.node_id,'source_node_id':source,'scene_version':scene_row['version'],'control_id':body.control_id}
            if phase=='motion_finish':
                value['manifest_path']=str(manifest)
                reference_ids=[(b.key,b.role,b.actor_id) for b in bindings]
                value['comparison']=hashlib.sha256(json.dumps([scene.model_dump(),compiled,reference_ids,{k:v for k,v in settings.items() if k!='mode'},3],sort_keys=True).encode()).hexdigest()
            con.execute('INSERT INTO video_jobs(id,user_id,state,stage,input,created,updated) VALUES(?,?,?,?,?,?,?)',(jid,uid(),'queued','等待控制预览' if phase=='motion_controls' else '等待白模转成片',json.dumps(value,ensure_ascii=False),now,now))
            con.execute('INSERT INTO motion_runs VALUES(?,?,?,?,?,?,?,?)',(uuid.uuid4().hex,uid(),cid,body.node_id,jid,phase,body.request_id,now))
            return {'id':jid}
    @router.post('/canvases/{cid}/motion-controls',status_code=202)
    def controls(cid:str,body:Submit):return submit(cid,body,'motion_controls')
    @router.post('/canvases/{cid}/motion-finish',status_code=202)
    def finish(cid:str,body:Submit):return submit(cid,body,'motion_finish')
    @router.get('/motion-controls/{jid}/manifest')
    def manifest(jid:str):
        with db() as con:
            row,value=task(jid,con)
            from .asset_center import require_available
            require_available(con,'generated',jid)
        if value['operation']!='motion_controls' or row['state']!='succeeded':raise HTTPException(404,'控制数据未完成')
        path=Path(row['output']).with_name('manifest.json');return json.loads(path.read_text())
    @router.get('/motion-controls/{jid}/download')
    def archive(jid:str):
        with db() as con:
            row,value=task(jid,con)
            from .asset_center import require_available
            require_available(con,'generated',jid)
        if value['operation']!='motion_controls' or row['state']!='succeeded':raise HTTPException(404,'控制数据未完成')
        path=Path(row['output']).with_name('controls.zip')
        if not path.is_file():raise HTTPException(404,'控制数据已移除')
        return FileResponse(path,filename='赋格深度控制.zip',headers={'Cache-Control':'private, no-store'})
