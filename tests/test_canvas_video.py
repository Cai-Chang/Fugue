import copy,json,secrets,time,uuid
from pathlib import Path
from fastapi import HTTPException
import pytest
from app.main import db,ROOT
from app import video_backend
from app.canvas_video import compile_video
from test_studio_workspace import client,upload
from test_storyboard import document,canvas

def video_document():
    doc=document();doc['nodes']=doc['nodes'][:3];doc['edges']=doc['edges'][:2]
    doc['nodes'][2]['shots'].append({'id':'shot2','duration':8,'prompt':'第二镜白色纸飞机飞过窗边','dialogue':'把愿望交给风','assets':[]})
    doc['nodes'].append({'id':'v','kind':'video_generator','x':1600,'y':0,'width':520,'height':350,'text':'','video_settings':{'mode':'reference','inherit_duration':True,'duration':5}})
    doc['edges'].append({'id':'sv','source':'board','source_shot_id':'shot2','target':'v'})
    return doc

def request(client,cid,**extra):return client.post('/api/v1/studio/canvases/'+cid+'/video-runs',json={'version':1,'node_id':'v','request_id':'request_'+uuid.uuid4().hex,**extra})

def test_specific_shot_binding_duration_and_stable_reorder(client):
    doc=video_document();a=compile_video(doc,'v');assert a['settings']['duration']==8 and '纸飞机' in a['prompt'] and '校门' not in a['prompt']
    doc['nodes'][2]['active_shot_id']='shot1';doc['nodes'][2]['shots'].reverse();b=compile_video(doc,'v');assert b['shot']['shot_id']=='shot2' and b['settings']['duration']==8
    cid,_=canvas(client,doc);assert client.get('/api/v1/studio/canvases/'+cid+'/video-plan?node_id=v').json()['shot']['shot_id']=='shot2'

def test_duration_mismatch_requires_explicit_override(client):
    doc=video_document();doc['nodes'][2]['shots'][1]['duration']=30
    with pytest.raises(HTTPException) as e:compile_video(doc,'v')
    assert e.value.status_code==422
    doc['nodes'][3]['video_settings']['inherit_duration']=False;assert compile_video(doc,'v')['settings']['duration']==5

def test_shot_references_text_mode_and_first_last(client):
    asset=upload(client);doc=video_document();doc['nodes'][2]['shots'][1]['assets']=[{k:asset[k] for k in ['key','name','kind']}]
    cid,_=canvas(client,doc);plan=client.get('/api/v1/studio/canvases/'+cid+'/video-plan?node_id=v').json();assert plan['references'][0]['url'] and '@图1' in plan['prompt'] and 'path' not in json.dumps(plan)
    doc['nodes'][3]['video_settings']['mode']='text';assert not compile_video(doc,'v')['references']
    doc['nodes'][3]['video_settings']['mode']='first_last';assert compile_video(doc,'v')['references'][0]['role']=='first'

def test_real_enqueue_idempotency_busy_and_result(client,monkeypatch):
    monkeypatch.setattr(video_backend,'configured',lambda:True)
    asset=upload(client);doc=video_document();doc['nodes'][2]['shots'][1]['assets']=[{k:asset[k] for k in ['key','name','kind']}];cid,_=canvas(client,doc);key='request_'+uuid.uuid4().hex
    r=request(client,cid,request_id=key);assert r.status_code==202,r.text;run=r.json()
    assert request(client,cid,request_id=key).json()['id']==run['id']
    assert request(client,cid).status_code==409
    with db() as con:
        job=con.execute('SELECT * FROM video_jobs WHERE id=?',(run['job_id'],)).fetchone();value=json.loads(job['input'])
        assert value['duration']==8 and value['kind']=='video' and '参考图1' in value['compiled_prompt']
        assert value['canvas_workflow']['shot']['shot_id']=='shot2' and len(value['reference_paths'])==1
        assert Path(value['reference_paths'][0]).is_file()
        folder=ROOT/'video/jobs'/run['job_id'];folder.mkdir(parents=True);out=folder/'video.mp4';out.write_bytes(b'fixture-video')
        con.execute("UPDATE video_jobs SET state='succeeded',progress=100,stage='生成完成',output=? WHERE id=?",(str(out),run['job_id']))
    result=client.get('/api/v1/studio/canvases/'+cid+'/video-runs/'+run['id']).json();assert result['asset']['kind']=='video' and client.get(result['asset']['url']).content==b'fixture-video'
    assert client.get('/api/v1/asset-center?kind=video').json()['total']==1

def test_wrong_owner_version_and_asset_rejected(client,monkeypatch):
    monkeypatch.setattr(video_backend,'configured',lambda:True);cid,_=canvas(client,video_document())
    assert request(client,cid,version=0).status_code==409
    client.post('/api/v1/logout');client.post('/api/v1/register',json={'username':'v_'+secrets.token_hex(4),'password':'video-canvas-password'})
    assert request(client,cid).status_code==404
    assert client.get('/api/v1/studio/canvases/'+cid+'/video-plan?node_id=v').status_code==404

def test_deleted_shot_invalid_and_resource_type_enforced(client):
    doc=video_document();doc['nodes'][2]['shots'].pop()
    cid=client.post('/api/v1/studio/canvases',json={'title':'bad'}).json()['id']
    assert client.put('/api/v1/studio/canvases/'+cid,json={'title':'bad','version':0,'document':doc}).status_code==422


@pytest.mark.parametrize('number',[1,2])
def test_manual_prompt_selects_exact_number_and_queue(client,monkeypatch,number):
    monkeypatch.setattr(video_backend,'configured',lambda:True)
    assets=[upload(client),upload(client)];doc=video_document();v=doc['nodes'][3]
    v['video_assets']=[{k:a[k] for k in ['key','name','kind']} for a in assets]
    v['actual_prompt']=f'女孩走向 @图{number} 中的窗户，镜头推进。'
    cid,_=canvas(client,doc);r=client.get('/api/v1/studio/canvases/'+cid+'/video-plan?node_id=v');assert r.status_code==200,r.text
    plan=r.json();assert plan['prompt']==v['actual_prompt'] and plan['manual_prompt']
    assert plan['references'][0]['key']==assets[number-1]['key'] and len(plan['references'])==1
    assert [r['tag'] for r in plan['available_references']]==['图1','图2']
    assert [r['used'] for r in plan['available_references']]==[number==1,number==2]
    r=request(client,cid);assert r.status_code==202,r.text
    with db() as con:
        value=json.loads(con.execute('SELECT input FROM video_jobs WHERE id=?',(r.json()['job_id'],)).fetchone()[0])
        assert value['prompt']==v['actual_prompt'] and '参考图1' in value['compiled_prompt']
        assert len(value['reference_paths'])==1
        mark=con.execute('SELECT source_key FROM video_internal_refs WHERE id=?',(value['references'][0]['asset_id'],)).fetchone()
        assert mark[0]==assets[number-1]['key']

@pytest.mark.parametrize('text',['','   ','画面参考 @图1','画面参考 @图3'])
def test_invalid_manual_prompt_blocks_queue(client,monkeypatch,text):
    monkeypatch.setattr(video_backend,'configured',lambda:True);doc=video_document();doc['nodes'][3]['actual_prompt']=text
    with db() as con:before=con.execute('SELECT COUNT(*) FROM video_jobs').fetchone()[0]
    cid,_=canvas(client,doc);assert request(client,cid).status_code==422
    with db() as con:assert con.execute('SELECT COUNT(*) FROM video_jobs').fetchone()[0]==before


def test_manual_prompt_reset_and_keyframes(client):
    asset=upload(client);doc=video_document();v=doc['nodes'][3]
    v['video_assets']=[{k:asset[k] for k in ['key','name','kind']}];v['actual_prompt']='自定义 @图1 画面'
    assert compile_video(doc,'v')['prompt']==v['actual_prompt']
    v['actual_prompt']=None;automatic=compile_video(doc,'v');assert not automatic['manual_prompt'] and '台词/旁白提示' in automatic['prompt']
    v['video_settings']['mode']='first_last';v['actual_prompt']='以@图1作为首帧，镜头推进'
    assert compile_video(doc,'v')['references'][0]['role']=='first'
    v['actual_prompt']='参考 @图1'
    with pytest.raises(HTTPException):compile_video(doc,'v')


def test_actual_prompt_restricted_to_video_nodes(client):
    from app.studio_workspace import CanvasNode
    from pydantic import ValidationError
    with pytest.raises(ValidationError):CanvasNode(id='n',kind='note',x=0,y=0,width=300,height=300,actual_prompt='bad')
