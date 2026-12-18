"""Owned inline editor modules; execution and media routes are separately validated."""
import re,json,time,uuid,hashlib
from pathlib import Path
from fastapi import HTTPException
from fastapi.responses import Response,FileResponse
from pydantic import BaseModel,Field,ConfigDict
from . import director_native as native,director_proxy

class Run(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version:int=Field(ge=0)
    request_id:str=Field(pattern=r'^[a-zA-Z0-9_-]{16,64}$')

NATIVE=Path(__file__).with_name('static')/'director-native'
def register(router,root,db,uid,canvas,resolve,public):
    def capabilities(catalog):
        cfg=director_proxy.config();models=Path('/data/bld/director/models');resources=cfg.get('resources',{})
        adapter=catalog['MiniMaxH3DirectorSemanticBridge']['input']['required']['adapter'][0]
        return {'semantic_bridge':{'ready':any(not x.startswith('(') and (models/'semantic_bridge'/x).is_file() for x in adapter),'reason':'需要语义桥模型权重'},'selflift':{'ready':bool(cfg.get('control_root')),'reason':'需要 H3 潜空间放大模型'},'refine':{'ready':bool(cfg.get('control_root')),'reason':'需要已配置的 H3 服务'},'face_refine':{'ready':(models/'ultralytics/bbox/face_yolov8m.pt').is_file(),'reason':'需要人脸检测模型与 Ultralytics'},'vsr':{'ready':bool(resources.get('relay_model') and resources.get('relay_vae') and (models/'diffusion_models'/resources['relay_model']).is_file() and (models/'vae'/resources['relay_vae']).is_file() and cfg.get('native_comfy_root')),'reason':'RelayVSR 模型或 Flash VAE 尚未就绪'}}
    def owned(cid,nid):
        with db() as con:
            doc=json.loads(canvas(cid,con)['document'])
            n=next((n for n in doc['nodes'] if n['id']==nid and n['kind']=='director'),None)
            if not n:raise HTTPException(404,'导演节点不存在')
            return n
    director_proxy.register(router,db,uid,owned)
    @router.post('/canvases/{cid}/director-native/{nid}/sources')
    def sources(cid:str,nid:str):
        import shutil
        from PIL import Image
        n=owned(cid,nid)
        with db() as con:
            doc=json.loads(canvas(cid,con)['document']);upstream=[x for e in doc.get('edges',[]) if e['target']==nid for x in doc['nodes'] if x['id']==e['source']]
            board=next((x for x in upstream if x['kind']=='storyboard'),None);shots=n.get('shots') or (board or {}).get('shots',[])
            common=list(n.get('video_assets') or [])
            for item in upstream:
                if item.get('resource'):common.append({'key':item['resource'],'kind':item['kind']})
                if item['kind']=='image_generator':
                    row=con.execute('SELECT job_id FROM canvas_image_runs WHERE canvas_id=? AND node_id=? AND user_id=? ORDER BY created DESC LIMIT 1',(cid,item['id'],uid())).fetchone()
                    if row:common.append({'key':'generated:'+row['job_id'],'kind':'image'})
            copied={}
            def refs(items):
                result=[]
                for item in items:
                    if item.get('kind')!='image' or item['key'] in [a['key'] for a in result]:continue
                    key=item['key']
                    if key not in copied:
                        original=resolve(key,con);p=director_proxy.folders()/'input'/(director_proxy.prefix(uid())+hashlib.sha256(key.encode()).hexdigest()+'.png');p.parent.mkdir(parents=True,exist_ok=True)
                        if not p.is_file():
                            temporary=p.with_name(p.stem+'.'+uuid.uuid4().hex+'.png')
                            try:
                                with Image.open(original['path']) as im:im.convert('RGB').save(temporary)
                                temporary.chmod(0o600);temporary.replace(p)
                            finally:temporary.unlink(missing_ok=True)
                        with Image.open(p) as im:width,height=im.size
                        p.chmod(0o600);copied[key]={'key':key,'imageFile':p.name,'fileName':p.name,'type':'input','subfolder':'','width':width,'height':height}
                    result.append({**copied[key],'index':len(result),'slot':len(result)})
                if len(result)>9:raise HTTPException(422,'每组参考图最多9张')
                return result
            global_refs=refs(common)
            compiled=[]
            for shot in shots:
                local=[a for a in refs(shot.get('assets',[])) if a['key'] not in {a['key'] for a in global_refs}]
                if len(global_refs)+len(local)>9:raise HTTPException(422,'公共参考与单镜参考合计最多9张图片')
                compiled.append({**shot,'refs':local})
            return {'prompt':'\n'.join(x.get('text','') for x in [*upstream,n] if x['kind'] in ('note','style','director')),'refs':global_refs,'shots':compiled}
    @router.get('/canvases/{cid}/director-native/{nid}/schema')
    def catalog(cid:str,nid:str):
        owned(cid,nid)
        value=native.schemas()
        return {'schemas':value,'capabilities':capabilities(value),'configured':bool(director_proxy.config().get('control_root')),'revision':'6aad6daaa8b80f4231ba624a5a85bcaf4df9fe26'}
    @router.get('/canvases/{cid}/director-native/{nid}/runs')
    def runs(cid:str,nid:str):
        n=owned(cid,nid);fingerprint=None
        if n.get('director_state'):
            state=native.validate_state(n['director_state']);state['widgets']['cache_name']=native.namespace(uid(),cid,nid)
            fingerprint=hashlib.sha256(json.dumps(state,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        with db() as con:
            result=[]
            for r in con.execute('SELECT r.*,j.state,j.stage,j.progress,j.error FROM canvas_director_runs r JOIN video_jobs j ON j.id=r.job_id WHERE r.canvas_id=? AND r.node_id=? AND r.user_id=? AND r.shot_id=? ORDER BY r.created DESC LIMIT 40',(cid,nid,uid(),'native')):
                asset=None
                if r['state']=='succeeded':
                    try:asset=public(resolve('generated:'+r['job_id'],con))
                    except HTTPException:pass
                folder=root/'video/jobs'/r['job_id'];exports=[];detail=None
                if asset and (folder/'director-exports.json').is_file():exports=json.loads((folder/'director-exports.json').read_text())
                if r['state'] in ('running','succeeded') and (folder/'director-progress.json').is_file():
                    try:detail=json.loads((folder/'director-progress.json').read_text())
                    except ValueError:pass
                result.append({k:r[k] for k in ('id','job_id','state','stage','progress','error','fingerprint')}|{'asset':asset,'exports':exports,'detail':detail,'stale':r['fingerprint']!=fingerprint})
            return {'items':result}
    @router.get('/canvases/{cid}/director-native/{nid}/exports/{jid}/{filename}')
    def export(cid:str,nid:str,jid:str,filename:str):
        owned(cid,nid)
        if not re.fullmatch(r'[a-f0-9]{32}',jid) or not re.fullmatch(r'[a-zA-Z0-9_.-]{1,160}\.mp4',filename):raise HTTPException(404)
        with db() as con:
            if not con.execute('SELECT 1 FROM canvas_director_runs WHERE canvas_id=? AND node_id=? AND user_id=? AND job_id=?',(cid,nid,uid(),jid)).fetchone():raise HTTPException(404)
            from .asset_center import available
            if not available(con,'generated',jid):raise HTTPException(404,'该作品已移入回收站')
        p=root/'video/jobs'/jid/'exports'/filename
        if not p.is_file():raise HTTPException(404)
        return FileResponse(p,media_type='video/mp4',filename=filename,headers={'Cache-Control':'private, no-store'})
    @router.post('/canvases/{cid}/director-native/{nid}/run',status_code=202)
    def run(cid:str,nid:str,body:Run):
        from . import video_backend
        from .canvas_director import ready
        if not ready() or not director_proxy.config().get('control_root'):raise HTTPException(503,'原生导演服务尚未配置')
        with db() as con:
            con.execute('BEGIN IMMEDIATE');saved=canvas(cid,con);n=next((n for n in json.loads(saved['document'])['nodes'] if n['id']==nid and n['kind']=='director'),None)
            if not n:raise HTTPException(404,'导演节点不存在')
            previous=con.execute('SELECT job_id,canvas_id,node_id,version FROM canvas_director_runs WHERE user_id=? AND request_id=?',(uid(),body.request_id)).fetchone()
            if previous:
                if (previous['canvas_id'],previous['node_id'],previous['version'])!=(cid,nid,body.version):raise HTTPException(409,'请求编号已用于其他输入')
                return {'job_id':previous['job_id']}
            if saved['version']!=body.version:raise HTTPException(409,'请保存最新画布后重试')
            if con.execute("SELECT 1 FROM video_jobs WHERE user_id=? AND state IN ('queued','running')",(uid(),)).fetchone():raise HTTPException(409,'已有生成任务，请等待或取消')
            state=native.validate_state(n.get('director_state') or {});w=state['widgets'];timeline=json.loads(w['timeline_data'] or '{}')
            director_proxy.validate_media(uid(),timeline)
            # The UI cannot select an external graph, model path, output prefix or cache owner.
            key=native.namespace(uid(),cid,nid);w['cache_name']=key
            fingerprint=hashlib.sha256(json.dumps(state,sort_keys=True,ensure_ascii=False).encode()).hexdigest();jid=uuid.uuid4().hex;rid=uuid.uuid4().hex;now=time.time()
            value={'operation':'director','director_native':state,'director_cache':key,'model':'minimax-h3-int8','kind':'video','prompt':n.get('text') or w.get('global_prompt') or '导演时间轴','compiled_prompt':w.get('global_prompt') or 'Director timeline','ratio':'16:9','resolution':'480P','duration':w['total_frames']/w['frame_rate'],'seed':w['seed'],'references':[],'reference_paths':[],'first':None,'last':None}
            con.execute('INSERT INTO video_jobs(id,user_id,state,stage,input,created,updated) VALUES(?,?,?,?,?,?,?)',(jid,uid(),'queued','等待原生导演时间轴',json.dumps(value,ensure_ascii=False),now,now))
            con.execute('INSERT INTO canvas_director_runs VALUES(?,?,?,?,?,?,?,?,?,?,?)',(rid,uid(),cid,nid,'native',jid,body.version,body.request_id,fingerprint,json.dumps(state,ensure_ascii=False),now))
            return {'job_id':jid}
    @router.get('/canvases/{cid}/director-native/{nid}/ui/{filename}')
    def module(cid:str,nid:str,filename:str):
        with db() as con:
            doc=json.loads(canvas(cid,con)['document'])
            if not any(n['id']==nid and n['kind']=='director' for n in doc['nodes']):raise HTTPException(404,'导演节点不存在')
        if not re.fullmatch(r'[a-zA-Z0-9_-]+\.js',filename) or not (NATIVE/filename).is_file():raise HTTPException(404)
        return Response((NATIVE/filename).read_bytes(),media_type='application/javascript',headers={'Cache-Control':'private, no-store'})
