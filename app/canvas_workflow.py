"""Typed image-only canvas execution; snapshots and jobs are account scoped."""
import hashlib,json,time,uuid
from pathlib import Path
from typing import Literal
from pydantic import BaseModel,Field,ConfigDict
from fastapi import HTTPException

class ImageSettings(BaseModel):
    model_config=ConfigDict(extra='forbid')
    model:Literal['qwen-image','minimax-h3-image']='qwen-image'
    ratio:Literal['21:9','16:9','4:3','1:1','3:4','9:16']='16:9'
    resolution:Literal['480P','720P','1080P','2K','4K']='720P'
    seed:int=Field(default=42,ge=0,le=2147483647)

class CanvasEdge(BaseModel):
    model_config=ConfigDict(extra='forbid')
    id:str=Field(pattern=r'^[a-zA-Z0-9_-]{1,64}$')
    source:str=Field(pattern=r'^[a-zA-Z0-9_-]{1,64}$')
    target:str=Field(pattern=r'^[a-zA-Z0-9_-]{1,64}$')
    target_shot_id:str|None=Field(default=None,pattern=r'^[a-zA-Z0-9_-]{1,64}$')
    source_shot_id:str|None=Field(default=None,pattern=r'^[a-zA-Z0-9_-]{1,64}$')

def validate_graph(nodes,edges):
    by_id={n.id:n for n in nodes};pairs=set();ids=set();degree={n.id:0 for n in nodes};children={n.id:[] for n in nodes}
    for edge in edges:
        pair=(edge.source,edge.target,edge.target_shot_id,edge.source_shot_id)
        if edge.id in ids or pair in pairs:raise ValueError('连线重复')
        ids.add(edge.id);pairs.add(pair)
        if edge.source not in by_id or edge.target not in by_id:raise ValueError('连线引用了不存在的节点')
        if edge.source==edge.target:raise ValueError('节点不能连接自己')
        if edge.source_shot_id:
            source=by_id[edge.source]
            if source.kind!='storyboard' or edge.source_shot_id not in {s.id for s in source.shots}:raise ValueError('镜头输出点不存在')
            if by_id[edge.target].kind!='video_generator':raise ValueError('逐镜输出当前仅连接视频生成节点')
        if by_id[edge.target].kind=='video_generator' and by_id[edge.source].kind=='video_generator':raise ValueError('视频生成结果不能作为图片参考')
        if edge.target_shot_id:
            target=by_id[edge.target]
            if target.kind!='storyboard' or edge.target_shot_id not in {s.id for s in target.shots}:raise ValueError('镜头连接点不存在')
            if by_id[edge.source].kind not in ('note','style','image','image_generator'):raise ValueError('镜头参考支持文字、画风或图片节点')
        source_kind=by_id[edge.source].kind;target_kind=by_id[edge.target].kind
        if target_kind=='director':
            if source_kind not in ('note','style','storyboard','image','image_generator') or edge.source_shot_id or edge.target_shot_id:raise ValueError('导演台接收完整分镜脚本、文字、画风与图片')
            degree[edge.target]+=1;children[edge.source].append(edge.target);continue
        if source_kind=='spatial' or target_kind=='motion_finish' or source_kind=='motion_finish':
            allowed=(source_kind=='spatial' and target_kind=='motion_finish') or (target_kind=='motion_finish' and source_kind in ('note','style','image','image_generator')) or (source_kind=='motion_finish' and target_kind=='video_concat')
            if not allowed:raise ValueError('白模转成片接收空间预演、提示词和图片；输出只连接片段拼接')
            degree[edge.target]+=1;children[edge.source].append(edge.target);continue
        if any(by_id[n].kind not in ('note','style','storyboard','image','image_generator','video_generator','video_concat','video') for n in (edge.source,edge.target)):raise ValueError('该节点类型不支持工作流连接')
        if source_kind in ('video','video_generator','video_concat') and target_kind!='video_concat':raise ValueError('视频结果只能连接片段拼接节点')
        if target_kind=='video_concat' and source_kind not in ('video','video_generator','video_concat'):raise ValueError('拼接只接收视频片段')
        degree[edge.target]+=1;children[edge.source].append(edge.target)
    ready=[n for n,d in degree.items() if not d];visited=0
    while ready:
        node=ready.pop();visited+=1
        for child in children[node]:
            degree[child]-=1
            if not degree[child]:ready.append(child)
    if visited!=len(nodes):raise ValueError('工作流不能包含循环连线')

def compile_image(document,node_id):
    by_id={n['id']:n for n in document['nodes']};target=by_id.get(node_id)
    if not target or target['kind']!='image_generator':raise HTTPException(422,'请选择图片生成节点')
    # Text, style and reference nodes carry upstream context through inserted nodes.
    # A generation node is a boundary: downstream receives its image, not its recipe.
    parents={key:[] for key in by_id}
    for edge in document.get('edges',[]):parents[edge['target']].append(edge['source'])
    incoming=[];seen=set();active={node_id}
    def visit(key):
        if key in active:raise HTTPException(422,'工作流不能包含循环连线')
        if key in seen:return
        active.add(key);item=by_id[key]
        if item['kind'] not in ('image_generator','storyboard'):
            for parent in parents[key]:visit(parent)
        active.remove(key);seen.add(key);incoming.append(item)
    for key in parents[node_id]:visit(key)
    prompts=[n.get('text','').strip() for n in incoming if n['kind']=='note']
    styles=[n.get('text','').strip() for n in incoming if n['kind']=='style']
    refs=[]
    for n in incoming:
        if n['kind']=='storyboard':
            shot=next((s for s in n.get('shots',[]) if s['id']==n.get('active_shot_id')),None)
            if not shot or not shot['prompt'].strip():raise HTTPException(422,'请先在分镜脚本中选用一个有画面提示词的镜头')
            from .storyboard import shot_references
            extra=shot_references(document,n['id'],shot['id'])
            prompts.extend([shot['prompt']]+extra['prompts']);styles.extend(extra['styles'])
            for key in extra['resources']:
                if key not in refs:refs.append(key)
            for asset in shot.get('assets',[]):
                if asset['kind']=='image' and asset['key'] not in refs:refs.append(asset['key'])
    for n in incoming:
        if n['kind'] in ('image','image_generator'):
            if not n.get('resource'):raise HTTPException(422,'上游图片尚未生成，请先运行上游节点')
            if n['resource'] not in refs:refs.append(n['resource'])
    if len(refs)>8:raise HTTPException(422,'一个图片节点最多接收8张参考图')
    own=target.get('text','').strip()
    if not any(prompts) and not own:raise HTTPException(422,'请连接文字节点，或填写图片生成节点的描述')
    prompt='\n'.join(p for p in prompts+[own]+['画风：'+s for s in styles if s] if p)
    if refs:prompt+='\n参考'+ '、'.join('@图'+str(i+1) for i in range(len(refs)))+'，结合上述描述生成图片。'
    if len(prompt)>6000:raise HTTPException(422,'合并后的描述超过6000字，请缩短输入')
    settings=ImageSettings.model_validate(target.get('settings') or {}).model_dump()
    value={'prompt':prompt,'resources':refs,'settings':settings}
    value['fingerprint']=hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    return value

class RunImage(BaseModel):
    version:int=Field(ge=0)
    node_id:str=Field(pattern=r'^[a-zA-Z0-9_-]{1,64}$')
    request_id:str=Field(pattern=r'^[a-zA-Z0-9_-]{16,64}$')

def register_routes(router,root,db,uid,canvas,resolve,public):
    from . import image_backend
    from .video_backend import VideoRequest
    def result(row,con):
        job=con.execute('SELECT * FROM video_jobs WHERE id=? AND user_id=?',(row['job_id'],uid())).fetchone()
        if not job:raise HTTPException(404,'生成任务不存在')
        output=None
        if job['state']=='succeeded':
            try:output=public(resolve('generated:'+job['id'],con))
            except HTTPException as error:
                if error.status_code!=404:raise
        current=json.loads(canvas(row['canvas_id'],con)['document'])
        try:stale=compile_image(current,row['node_id'])['fingerprint']!=row['fingerprint']
        except HTTPException:stale=True
        return {'id':row['id'],'job_id':job['id'],'node_id':row['node_id'],'source_version':row['source_version'],
                'state':job['state'],'stage':job['stage'],'progress':job['progress'],'error':job['error'],'asset':output,'stale':stale}
    @router.post('/canvases/{cid}/image-runs',status_code=202)
    def run(cid:str,body:RunImage):
        created=[]
        try:
            with db() as con:
                con.execute('BEGIN IMMEDIATE');saved=canvas(cid,con)
                existing=con.execute('SELECT * FROM canvas_image_runs WHERE user_id=? AND request_id=?',(uid(),body.request_id)).fetchone()
                if existing:
                    if (existing['canvas_id'],existing['node_id'],existing['source_version'])!=(cid,body.node_id,body.version):raise HTTPException(409,'提交编号已用于其他输入')
                    return result(existing,con)
                if saved['version']!=body.version:raise HTTPException(409,'画布版本已变化，请先保存并重新运行')
                if not image_backend.configured():raise HTTPException(503,'图片生成服务尚未配置')
                if con.execute("SELECT 1 FROM video_jobs WHERE user_id=? AND state IN ('queued','running')",(uid(),)).fetchone():raise HTTPException(409,'已有图片或视频任务在处理，请等待或取消')
                document=json.loads(saved['document']);compiled=compile_image(document,body.node_id);refs=[];paths={}
                from PIL import Image
                for i,key in enumerate(compiled['resources'],1):
                    source=resolve(key,con)
                    if source['kind']!='image':raise HTTPException(422,'只允许图片作为参考输入')
                    aid=uuid.uuid4().hex;folder=root/'video/references'/uid();folder.mkdir(parents=True,exist_ok=True);path=folder/(aid+'.png');created.append(path)
                    with Image.open(source['path']) as image:
                        if image.width*image.height>20_000_000:raise HTTPException(422,'参考图片像素过大')
                        image.convert('RGB').save(path,'PNG')
                    path.chmod(0o600);con.execute('INSERT INTO video_assets(id,user_id,name,path,created) VALUES(?,?,?,?,?)',(aid,uid(),source['name'],str(path),time.time()));paths[aid]=str(path)
                    from .resource_provenance import mark
                    mark(con,aid,uid(),key)
                    refs.append({'asset_id':aid,'tag':'图'+str(i),'role':'reference'})
                request=VideoRequest(kind='image',prompt=compiled['prompt'],references=refs,**compiled['settings'])
                value=image_backend.prepare(request,lambda aid:paths[aid])
                jid=uuid.uuid4().hex;rid=uuid.uuid4().hex;now=time.time()
                value['canvas_workflow']={'canvas_id':cid,'node_id':body.node_id,'run_id':rid,'version':body.version,'fingerprint':compiled['fingerprint']}
                con.execute('INSERT INTO video_jobs(id,user_id,state,stage,input,created,updated) VALUES(?,?,?,?,?,?,?)',(jid,uid(),'queued','等待图片生成',json.dumps(value,ensure_ascii=False),now,now))
                con.execute('INSERT INTO canvas_image_runs VALUES(?,?,?,?,?,?,?,?,?,?)',(rid,uid(),cid,body.node_id,body.version,jid,body.request_id,compiled['fingerprint'],json.dumps(compiled,ensure_ascii=False),now))
                return result(con.execute('SELECT * FROM canvas_image_runs WHERE id=?',(rid,)).fetchone(),con)
        except BaseException:
            for p in created:p.unlink(missing_ok=True)
            raise
    @router.get('/canvases/{cid}/image-runs')
    def runs(cid:str):
        with db() as con:
            canvas(cid,con)
            rows=con.execute('SELECT * FROM canvas_image_runs WHERE canvas_id=? AND user_id=? ORDER BY created DESC LIMIT 100',(cid,uid())).fetchall()
            return {'items':[result(row,con) for row in rows]}
    @router.get('/canvases/{cid}/image-runs/{rid}')
    def run_status(cid:str,rid:str):
        with db() as con:
            canvas(cid,con);row=con.execute('SELECT * FROM canvas_image_runs WHERE id=? AND canvas_id=? AND user_id=?',(rid,cid,uid())).fetchone()
            if not row:raise HTTPException(404,'工作流任务不存在或无权访问')
            return result(row,con)
