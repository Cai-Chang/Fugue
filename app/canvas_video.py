"""Shot-bound video generation on the existing durable video queue."""
import hashlib,json,time,uuid
from typing import Literal
from pathlib import Path
from pydantic import BaseModel,Field,ConfigDict
from fastapi import HTTPException

class VideoSettings(BaseModel):
    model_config=ConfigDict(extra='forbid')
    model:Literal['minimax-h3-int8']='minimax-h3-int8'
    mode:Literal['text','reference','first_last']='reference'
    ratio:Literal['16:9','9:16','1:1','4:3','3:4']='16:9'
    resolution:Literal['480P','768P']='768P'
    duration:int=Field(default=5,ge=5,le=15)
    inherit_duration:bool=True
    seed:int=Field(default=42,ge=0,le=2147483647)

def initialize(db):
    with db() as con:con.execute('''CREATE TABLE IF NOT EXISTS canvas_video_runs(
      id TEXT PRIMARY KEY,user_id TEXT NOT NULL,canvas_id TEXT NOT NULL,node_id TEXT NOT NULL,
      source_version INTEGER NOT NULL,job_id TEXT NOT NULL,request_id TEXT NOT NULL,
      fingerprint TEXT NOT NULL,snapshot TEXT NOT NULL,created REAL NOT NULL,UNIQUE(user_id,request_id))''')

def compile_video(document,node_id):
    from .storyboard import shot_references
    by={n['id']:n for n in document['nodes']};target=by.get(node_id)
    if not target or target['kind']!='video_generator':raise HTTPException(422,'请选择视频生成节点')
    settings=VideoSettings.model_validate(target.get('video_settings') or {}).model_dump();incoming=[];seen=set();bindings=[]
    parents={key:[] for key in by}
    for e in document.get('edges',[]):parents[e['target']].append(e)
    def visit(key,shot_id=None):
        if (key,shot_id) in seen:return
        seen.add((key,shot_id));n=by[key]
        if n['kind']=='storyboard':bindings.append((n,shot_id or n.get('active_shot_id')));return
        if n['kind'] not in ('image_generator','video_generator'):
            for e in parents[key]:visit(e['source'],e.get('source_shot_id'))
        incoming.append(n)
    for e in parents[node_id]:visit(e['source'],e.get('source_shot_id'))
    if len(bindings)>1:raise HTTPException(422,'一个视频节点只能绑定一个镜头')
    prompts=[];styles=[];resources=[];dialogue='';shot_meta=None;shot_prompt=''
    if bindings:
        board,sid=bindings[0];shot=next((s for s in board.get('shots',[]) if s['id']==sid),None)
        if not shot:raise HTTPException(422,'绑定的镜头不存在，请重新连接镜头')
        extra=shot_references(document,board['id'],sid);prompts+=extra['prompts'];styles+=extra['styles'];resources+=extra['resources'];dialogue=shot.get('dialogue','');shot_prompt=shot['prompt']
        resources.extend(a['key'] for a in shot.get('assets',[]) if a['kind']=='image')
        shot_meta={'board_id':board['id'],'shot_id':sid,'number':board['shots'].index(shot)+1,'duration':shot['duration']}
        if settings['inherit_duration']:
            duration=shot['duration']
            if int(duration)!=duration or not 5<=duration<=15:raise HTTPException(422,'该镜头时长超出当前视频模型的5—15整数秒范围，请取消“沿用镜头时长”并手动设置')
            settings['duration']=int(duration)
    for n in incoming:
        if n['kind']=='note' and n.get('text'):prompts.append(n['text'])
        elif n['kind']=='style' and n.get('text'):styles.append(n['text'])
        elif n['kind'] in ('image','image_generator'):
            if not n.get('resource'):raise HTTPException(422,'参考图片尚未生成或已移除')
            resources.append(n['resource'])
        elif n['kind']=='video_generator':raise HTTPException(422,'视频生成节点不能作为图片参考')
    own=target.get('text','').strip() or shot_prompt.strip()
    prompt='\n'.join(p for p in [own]+prompts+['画风：'+s for s in styles if s]+(['台词/旁白提示：'+dialogue] if dialogue else []) if p)
    resources.extend(a['key'] for a in target.get('video_assets',[]));resources=list(dict.fromkeys(resources))
    if settings['mode']=='text':resources=[]
    if settings['mode']=='first_last' and not 1<=len(resources)<=2:raise HTTPException(422,'首尾帧模式需要1—2张图片；第一张为首帧，第二张为尾帧')
    if settings['mode']=='reference' and len(resources)>6:raise HTTPException(422,'当前视频模型最多6张全能参考图')
    roles=['first','last'] if settings['mode']=='first_last' else ['reference']*len(resources)
    refs=[{'key':key,'tag':'图'+str(i+1),'role':roles[i]} for i,key in enumerate(resources)]
    if refs:prompt+='\n'+ '；'.join(('以@'+r['tag']+'作为'+{'first':'首帧','last':'尾帧','reference':'参考图'}[r['role']]) for r in refs)
    automatic_prompt=prompt
    manual=target.get('actual_prompt') is not None
    if manual:prompt=target['actual_prompt']
    if not prompt.strip():raise HTTPException(422,'实际提交描述不能为空，请填写内容或恢复自动合并')
    if len(prompt)>6000:raise HTTPException(422,'合并后的视频提示词超过6000字，请缩短输入')
    # Keep numbering tied to the candidate resource map, then resolve only the
    # images actually mentioned in the final editable text. Never bind by a name alone.
    from .video_references import infer_bindings
    from .video_backend import Reference
    ids={format(i+1,'032x'):r for i,r in enumerate(refs)}
    bindings=infer_bindings(prompt,[Reference(asset_id=k,tag=r['tag'],role=r['role']) for k,r in ids.items()])
    selected=[ids[b['asset_id']]|{'role':b['role']} for b in bindings]
    if refs and not selected:raise HTTPException(422,'实际提交描述未引用参考图，请使用 @图1 等编号，或切换纯文字模式')
    if settings['mode']=='first_last' and any(r['role']=='reference' for r in selected):raise HTTPException(422,'首尾帧模式请明确写明“@图1作为首帧”或“@图2作为尾帧”')
    value={'prompt':prompt,'references':selected,'settings':settings,'shot':shot_meta}
    value['fingerprint']=hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    return value|{'available_references':refs,'automatic_prompt':automatic_prompt,'manual_prompt':manual}

class RunVideo(BaseModel):
    version:int=Field(ge=0)
    node_id:str=Field(pattern=r'^[a-zA-Z0-9_-]{1,64}$')
    request_id:str=Field(pattern=r'^[a-zA-Z0-9_-]{16,64}$')

def register(router,root,db,uid,canvas,resolve,public):
    from . import video_backend
    def result(row,con):
        job=con.execute('SELECT * FROM video_jobs WHERE id=? AND user_id=?',(row['job_id'],uid())).fetchone()
        if not job:raise HTTPException(404,'视频任务不存在')
        asset=None
        if job['state']=='succeeded':
            try:asset=public(resolve('generated:'+job['id'],con))
            except HTTPException:pass
        try:stale=compile_video(json.loads(canvas(row['canvas_id'],con)['document']),row['node_id'])['fingerprint']!=row['fingerprint']
        except HTTPException:stale=True
        return {'id':row['id'],'node_id':row['node_id'],'job_id':row['job_id'],'state':job['state'],'stage':job['stage'],'progress':job['progress'],'error':job['error'],'asset':asset,'stale':stale}
    @router.get('/canvases/{cid}/video-plan')
    def plan(cid:str,node_id:str):
        with db() as con:
            value=compile_video(json.loads(canvas(cid,con)['document']),node_id)
            for ref in value['references']:
                asset=resolve(ref['key'],con)
                if asset['kind']!='image':raise HTTPException(422,'视频参考必须是图片')
                ref.update(name=asset['name'],url=public(asset)['url'])
            selected={r['key'] for r in value['references']}
            for ref in value['available_references']:
                try:
                    asset=resolve(ref['key'],con)
                    ref.update(name=asset['name'],url=public(asset)['url'],used=ref['key'] in selected,available=True)
                except HTTPException:ref.update(name='图片已移除或不可用',url=None,used=False,available=False)
            return value|{'ready':video_backend.configured()}
    @router.post('/canvases/{cid}/video-runs',status_code=202)
    def run(cid:str,body:RunVideo):
        created=[]
        try:
            with db() as con:
                con.execute('BEGIN IMMEDIATE');saved=canvas(cid,con)
                prior=con.execute('SELECT * FROM canvas_video_runs WHERE user_id=? AND request_id=?',(uid(),body.request_id)).fetchone()
                if prior:
                    if (prior['canvas_id'],prior['node_id'],prior['source_version'])!=(cid,body.node_id,body.version):raise HTTPException(409,'提交编号已用于其他输入')
                    return result(prior,con)
                if saved['version']!=body.version:raise HTTPException(409,'画布版本已变化，请先保存再运行')
                if not video_backend.configured():raise HTTPException(503,'视频生成服务尚未配置')
                if con.execute("SELECT 1 FROM video_jobs WHERE user_id=? AND state IN ('queued','running')",(uid(),)).fetchone():raise HTTPException(409,'已有图片或视频任务在处理，请等待或取消')
                compiled=compile_video(json.loads(saved['document']),body.node_id);refs=[];paths={}
                from PIL import Image
                for ref in compiled['references']:
                    source=resolve(ref['key'],con)
                    if source['kind']!='image':raise HTTPException(422,'视频参考必须是图片')
                    aid=uuid.uuid4().hex;folder=root/'video/references'/uid();folder.mkdir(parents=True,exist_ok=True);p=folder/(aid+'.png');created.append(p)
                    with Image.open(source['path']) as image:
                        if image.width*image.height>20_000_000:raise HTTPException(422,'参考图片像素过大')
                        image.convert('RGB').save(p,'PNG')
                    p.chmod(0o600);con.execute('INSERT INTO video_assets VALUES(?,?,?,?,?)',(aid,uid(),source['name'],str(p),time.time()));paths[aid]=str(p)
                    from .resource_provenance import mark
                    mark(con,aid,uid(),ref['key'])
                    refs.append({'asset_id':aid,'tag':ref['tag'],'role':ref['role']})
                settings={k:v for k,v in compiled['settings'].items() if k not in ('mode','inherit_duration')}
                value=video_backend.prepare(video_backend.VideoRequest(prompt=compiled['prompt'],references=refs,**settings),lambda aid:paths[aid])
                jid=uuid.uuid4().hex;rid=uuid.uuid4().hex;now=time.time();value['canvas_workflow']={'canvas_id':cid,'node_id':body.node_id,'run_id':rid,'version':body.version,'shot':compiled['shot'],'fingerprint':compiled['fingerprint']}
                con.execute('INSERT INTO video_jobs(id,user_id,state,stage,input,created,updated) VALUES(?,?,?,?,?,?,?)',(jid,uid(),'queued','等待视频生成',json.dumps(value,ensure_ascii=False),now,now))
                con.execute('INSERT INTO canvas_video_runs VALUES(?,?,?,?,?,?,?,?,?,?)',(rid,uid(),cid,body.node_id,body.version,jid,body.request_id,compiled['fingerprint'],json.dumps(compiled,ensure_ascii=False),now))
                return result(con.execute('SELECT * FROM canvas_video_runs WHERE id=?',(rid,)).fetchone(),con)
        except BaseException:
            for p in created:p.unlink(missing_ok=True)
            raise
    @router.get('/canvases/{cid}/video-runs')
    def runs(cid:str):
        with db() as con:
            canvas(cid,con);return {'items':[result(r,con) for r in con.execute('SELECT * FROM canvas_video_runs WHERE canvas_id=? AND user_id=? ORDER BY created DESC LIMIT 100',(cid,uid()))]}
    @router.get('/canvases/{cid}/video-runs/{rid}')
    def status(cid:str,rid:str):
        with db() as con:
            canvas(cid,con);r=con.execute('SELECT * FROM canvas_video_runs WHERE id=? AND canvas_id=? AND user_id=?',(rid,cid,uid())).fetchone()
            if not r:raise HTTPException(404,'视频任务不存在或无权访问')
            return result(r,con)
