"""Owner-scoped Director shot batches on the durable video queue."""
import copy,hashlib,json,os,time,uuid
from pathlib import Path
from fastapi import HTTPException
from pydantic import BaseModel,Field,ConfigDict
from .canvas_video import compile_video,VideoSettings

REVISION='6aad6daaa8b80f4231ba624a5a85bcaf4df9fe26'
def ready():
    return Path(os.environ.get('FUGUE_DIRECTOR_CONFIG','/data/bld/director/config.json')).is_file() and Path('/data/bld/director/ACCEPTED').is_file()
def initialize(db):
    with db() as c:c.execute('CREATE TABLE IF NOT EXISTS canvas_director_runs(id TEXT PRIMARY KEY,user_id TEXT,canvas_id TEXT,node_id TEXT,shot_id TEXT,job_id TEXT,version INTEGER,request_id TEXT,fingerprint TEXT,snapshot TEXT,created REAL)')

def compile_plan(document,node_id):
    doc=copy.deepcopy(document);n=next((n for n in doc['nodes'] if n['id']==node_id and n['kind']=='director'),None)
    if not n:raise HTTPException(422,'请选择导演工作台节点')
    boards=[x for e in doc.get('edges',[]) if e['target']==node_id for x in doc['nodes'] if x['id']==e['source'] and x['kind']=='storyboard']
    if len(boards)>1:raise HTTPException(422,'导演台只能连接一个分镜脚本')
    if boards:
        board=boards[0]
        if n.get('director_override') or n.get('shots'):board['shots']=n.get('shots',[])
    else:
        bid='director_board_'+node_id
        while any(x['id']==bid for x in doc['nodes']):bid+='_'
        board={'id':bid,'kind':'storyboard','shots':n.get('shots',[])};doc['nodes'].append(board)
        doc.setdefault('edges',[]).append({'id':'director_board_edge','source':board['id'],'target':node_id})
    if not board['shots']:raise HTTPException(422,'请连接分镜脚本或添加镜头')
    if len(board['shots'])>12:raise HTTPException(422,'基础版每个导演台最多12个镜头')
    global_text=n.get('text','');n['kind']='video_generator';n.pop('actual_prompt',None)
    settings=VideoSettings.model_validate(n.get('video_settings') or {}).model_dump();settings['inherit_duration']=True
    n['video_settings']=settings;rows=[]
    for shot in board['shots']:
        n['text']='\n'.join(x for x in [global_text,shot['prompt']] if x)
        for e in doc['edges']:
            if e['target']==node_id and e['source']==board['id']:e['source_shot_id']=shot['id']
        value=compile_video(doc,node_id);value['shot_id']=shot['id'];value['number']=len(rows)+1
        value['revision']=REVISION;rows.append(value)
    return rows

class Submit(BaseModel):
    model_config=ConfigDict(extra='forbid')
    version:int=Field(ge=0)
    node_id:str=Field(pattern=r'^[a-zA-Z0-9_-]{1,64}$')
    shot_ids:list[str]=Field(min_length=1,max_length=12)
    request_id:str=Field(pattern=r'^[a-zA-Z0-9_-]{16,64}$')
    reuse:bool=True

def register(router,root,db,uid,canvas,resolve,public):
    from . import video_backend
    def plans(con,cid,nid):
        rows=compile_plan(json.loads(canvas(cid,con)['document']),nid)
        for row in rows:
            for r in row['references']:
                a=resolve(r['key'],con)
                if a['kind']!='image':raise HTTPException(422,'基础版参考素材仅支持图片')
                r.update(name=a['name'],url=public(a)['url'],sha256=hashlib.sha256(Path(a['path']).read_bytes()).hexdigest())
            row['fingerprint']=hashlib.sha256(json.dumps({k:v for k,v in row.items() if k not in ('fingerprint','automatic_prompt')},sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        return rows
    def output(r,con,compiled=None):
        j=con.execute('SELECT * FROM video_jobs WHERE id=? AND user_id=?',(r['job_id'],uid())).fetchone()
        if not j:return None
        asset=None
        if j['state']=='succeeded':
            try:asset=public(resolve('generated:'+j['id'],con))
            except HTTPException:pass
        return {k:r[k] for k in ['id','node_id','shot_id','job_id','fingerprint']}|{k:j[k] for k in ['state','stage','progress','error']}|{'asset':asset,'stale':compiled is None or r['fingerprint']!=compiled['fingerprint']}
    @router.get('/canvases/{cid}/director-plan')
    def plan(cid:str,node_id:str):
        with db() as con:return {'ready':ready() and video_backend.configured(),'revision':REVISION,'shots':plans(con,cid,node_id)}
    @router.get('/canvases/{cid}/director-runs')
    def runs(cid:str,node_id:str):
        with db() as con:
            canvas(cid,con)
            try:current={x['shot_id']:x for x in plans(con,cid,node_id)}
            except HTTPException:current={}
            items=[output(r,con,current.get(r['shot_id'])) for r in con.execute('SELECT * FROM canvas_director_runs WHERE canvas_id=? AND node_id=? AND user_id=? ORDER BY created DESC LIMIT 200',(cid,node_id,uid()))]
            return {'items':[x for x in items if x]}
    @router.post('/canvases/{cid}/director-runs',status_code=202)
    def submit(cid:str,body:Submit):
        created=[]
        try:
            with db() as con:
                con.execute('BEGIN IMMEDIATE');saved=canvas(cid,con)
                prior=con.execute('SELECT * FROM canvas_director_runs WHERE user_id=? AND request_id=?',(uid(),body.request_id)).fetchall()
                if prior:
                    if any((r['canvas_id'],r['node_id'],r['version'])!=(cid,body.node_id,body.version) for r in prior) or {r['shot_id'] for r in prior}!=set(body.shot_ids):raise HTTPException(409,'提交编号已用于其他输入')
                    return {'items':[output(r,con,json.loads(r['snapshot'])) for r in prior]}
                if saved['version']!=body.version:raise HTTPException(409,'画布已变化，请保存后重试')
                if not ready() or not video_backend.configured():raise HTTPException(503,'导演引擎尚未完成推理验收')
                if con.execute("SELECT 1 FROM video_jobs WHERE user_id=? AND state IN ('queued','running')",(uid(),)).fetchone():raise HTTPException(409,'已有生成任务，请等待或取消')
                rows=plans(con,cid,body.node_id)
                if len(set(body.shot_ids))!=len(body.shot_ids) or not set(body.shot_ids)<={r['shot_id'] for r in rows}:raise HTTPException(422,'选中的镜头不存在或重复')
                for row in rows:
                    if row['shot_id'] not in body.shot_ids:continue
                    cached=None
                    if body.reuse:
                        for old in con.execute('SELECT * FROM canvas_director_runs WHERE user_id=? AND canvas_id=? AND node_id=? AND shot_id=? AND fingerprint=? ORDER BY created DESC',(uid(),cid,body.node_id,row['shot_id'],row['fingerprint'])):
                            v=output(old,con,row)
                            if v and v['asset']:cached=old['job_id'];break
                    jid=cached or uuid.uuid4().hex;rid=uuid.uuid4().hex;now=time.time()
                    if not cached:
                        from PIL import Image
                        refs=[];paths={}
                        for ref in row['references']:
                            source=resolve(ref['key'],con);aid=uuid.uuid4().hex;p=root/'video/references'/uid()/(aid+'.png');p.parent.mkdir(parents=True,exist_ok=True);created.append(p)
                            with Image.open(source['path']) as im:im.convert('RGB').save(p,'PNG')
                            p.chmod(0o600);con.execute('INSERT INTO video_assets VALUES(?,?,?,?,?)',(aid,uid(),source['name'],str(p),now))
                            from .resource_provenance import mark
                            mark(con,aid,uid(),ref['key']);paths[aid]=str(p);refs.append({'asset_id':aid,'tag':ref['tag'],'role':ref['role']})
                        settings={k:v for k,v in row['settings'].items() if k not in ('mode','inherit_duration')}
                        value=video_backend.prepare(video_backend.VideoRequest(prompt=row['prompt'],references=refs,**settings),lambda aid:paths[aid])
                        value.update(operation='director',director_revision=REVISION,director_shot=row['shot_id'])
                        con.execute('INSERT INTO video_jobs(id,user_id,state,stage,input,created,updated) VALUES(?,?,?,?,?,?,?)',(jid,uid(),'queued','等待导演镜头 '+str(row['number']),json.dumps(value,ensure_ascii=False),now,now))
                    con.execute('INSERT INTO canvas_director_runs VALUES(?,?,?,?,?,?,?,?,?,?,?)',(rid,uid(),cid,body.node_id,row['shot_id'],jid,body.version,body.request_id,row['fingerprint'],json.dumps(row,ensure_ascii=False),now))
                return {'items':[output(r,con,json.loads(r['snapshot'])) for r in con.execute('SELECT * FROM canvas_director_runs WHERE user_id=? AND request_id=? ORDER BY created',(uid(),body.request_id))]}
        except BaseException:
            for p in created:p.unlink(missing_ok=True)
            raise
