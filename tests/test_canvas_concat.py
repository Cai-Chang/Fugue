import json,secrets,time,uuid
from pathlib import Path
import pytest
from fastapi import HTTPException
from app.main import db,ROOT
from app import canvas_concat,resource_provenance,video_backend
from test_studio_workspace import client,upload
from test_gallery import completed
from test_canvas_video import video_document

def make_canvas(client):
    a,_=completed(client,'video',prompt='第一镜');b,_=completed(client,'video',prompt='第二镜')
    doc={'nodes':[{'id':'a','kind':'video','resource':'generated:'+a,'x':0,'y':0},{'id':'b','kind':'video','resource':'generated:'+b,'x':0,'y':300},{'id':'join','kind':'video_concat','x':400,'y':0,'text':'完整片段','concat_order':['node:b','node:a'],'concat_settings':{'ratio':'16:9','resolution':'720P','fps':30,'audio':'keep'}}],'edges':[{'id':'e1','source':'a','target':'join'},{'id':'e2','source':'b','target':'join'}]}
    cid=client.post('/api/v1/studio/canvases',json={'title':'拼接测试'}).json()['id'];r=client.put('/api/v1/studio/canvases/'+cid,json={'title':'拼接测试','version':0,'document':doc});assert r.status_code==200,r.text
    return cid,doc,a,b

def submit(client,cid,**extra):return client.post('/api/v1/studio/canvases/'+cid+'/concat-runs',json={'version':1,'node_id':'join','request_id':'request_'+uuid.uuid4().hex,**extra})

def test_order_queue_and_idempotency(client,monkeypatch):
    monkeypatch.setattr(canvas_concat,'binaries',lambda:('ffmpeg','ffprobe'));cid,doc,a,b=make_canvas(client);compiled=canvas_concat.compile_concat(doc,'join');assert [s['key'] for s in compiled['clips']]==['generated:'+b,'generated:'+a]
    key='request_'+uuid.uuid4().hex;r=submit(client,cid,request_id=key);assert r.status_code==202,r.text
    assert submit(client,cid,request_id=key).json()['id']==r.json()['id'];assert submit(client,cid).status_code==409
    with db() as con:
        row=con.execute('SELECT * FROM video_jobs WHERE id=?',(r.json()['job_id'],)).fetchone();value=json.loads(row['input'])
        assert value['operation']=='concat' and value['concat_clips'][0]['key']=='generated:'+b
    assert 'path' not in json.dumps(r.json())
    assert client.get('/api/v1/studio/canvases/'+cid+'/concat-runs').json()['items'][0]['id']==r.json()['id']

def test_missing_binary_version_owner_and_incomplete_input(client,monkeypatch):
    cid,doc,a,b=make_canvas(client);monkeypatch.setattr(canvas_concat,'binaries',lambda:(None,None));assert submit(client,cid).status_code==503
    monkeypatch.setattr(canvas_concat,'binaries',lambda:('ffmpeg','ffprobe'));assert submit(client,cid,version=0).status_code==409
    client.post('/api/v1/logout');client.post('/api/v1/register',json={'username':'concat_'+secrets.token_hex(4),'password':'concat-test-password'});assert submit(client,cid).status_code==404
    doc['nodes'][1]['resource']=None
    with pytest.raises(HTTPException):canvas_concat.compile_concat(doc,'join')

def test_wrong_media_and_cycle_rejected(client):
    cid,doc,a,b=make_canvas(client);doc['nodes'][0]['kind']='image'
    assert client.put('/api/v1/studio/canvases/'+cid,json={'title':'bad','version':1,'document':doc}).status_code==422
    doc['nodes'][0]['kind']='video_concat';doc['edges'].append({'id':'cycle','source':'join','target':'a'})
    assert client.put('/api/v1/studio/canvases/'+cid,json={'title':'bad','version':1,'document':doc}).status_code==422

def test_internal_task_references_hidden_originals_preserved(client,monkeypatch):
    from app import canvas_video
    monkeypatch.setattr(video_backend,'configured',lambda:True);asset=upload(client);doc=video_document();doc['nodes'][2]['shots'][1]['assets']=[{k:asset[k] for k in ['key','name','kind']}]
    cid=client.post('/api/v1/studio/canvases',json={'title':'参考图测试'}).json()['id'];client.put('/api/v1/studio/canvases/'+cid,json={'title':'参考图测试','version':0,'document':doc})
    initial=client.get('/api/v1/studio/assets?kind=image').json()['total']
    for i in range(2):
        r=client.post('/api/v1/studio/canvases/'+cid+'/video-runs',json={'version':1,'node_id':'v','request_id':'request_'+uuid.uuid4().hex});assert r.status_code==202,r.text
        with db() as con:con.execute("UPDATE video_jobs SET state='canceled' WHERE id=?",(r.json()['job_id'],))
    assert client.get('/api/v1/studio/assets?kind=image').json()['total']==initial
    with db() as con:
        copies=con.execute('SELECT a.id,a.path FROM video_assets a JOIN video_internal_refs r ON r.id=a.id').fetchall();assert len(copies)>=2 and all(Path(r['path']).is_file() for r in copies)
        con.executemany('DELETE FROM video_internal_refs WHERE id=?',[(r['id'],) for r in copies])
    resource_provenance.initialize(db);resource_provenance.initialize(db)
    assert client.get('/api/v1/studio/assets?kind=image').json()['total']==initial
    assert client.get(asset['url']).status_code==200

def test_asset_conversion_reference_not_duplicated(client):
    asset=upload(client);initial=client.get('/api/v1/studio/assets?kind=image').json()['total'];source,aid=asset['key'].split(':')
    r=client.post('/api/v1/studio/assets/'+source+'/'+aid+'/reference');assert r.status_code==201,r.text
    assert client.get('/api/v1/studio/assets?kind=image').json()['total']==initial
