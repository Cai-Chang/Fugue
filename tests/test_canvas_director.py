import copy,json,uuid
import pytest
from fastapi import HTTPException
from app import canvas_director,video_backend
from app.main import db,ROOT
from app.canvas_director import compile_plan
from test_studio_workspace import client,upload
from test_storyboard import canvas

def document():
 return {'nodes':[{'id':'board','kind':'storyboard','shots':[{'id':'s1','duration':5,'prompt':'第一镜，蓝色杯子','dialogue':'你好','assets':[]},{'id':'s2','duration':6,'prompt':'第二镜，窗边的书','dialogue':'再见','assets':[]}]},{'id':'dir','kind':'director','text':'温暖晨光','video_settings':{'mode':'reference','resolution':'480P'}}],'edges':[{'id':'bd','source':'board','target':'dir'}]}

def submit(client,cid,**kw):
 return client.post('/api/v1/studio/canvases/'+cid+'/director-runs',json={'node_id':'dir','version':1,'request_id':uuid.uuid4().hex,'shot_ids':['s1','s2'],**kw})

def test_director_compiles_all_shots_without_cross_contamination():
 doc=document();before=copy.deepcopy(doc);rows=compile_plan(doc,'dir')
 assert len(rows)==2 and '蓝色杯子' in rows[0]['prompt'] and '窗边的书' not in rows[0]['prompt']
 assert rows[1]['settings']['duration']==6 and '再见' in rows[1]['prompt'] and '你好' not in rows[1]['prompt']
 assert doc==before
 doc['nodes'][1].update(director_override=True,shots=[])
 with pytest.raises(HTTPException):compile_plan(doc,'dir')

def test_director_duration_and_multiple_boards_rejected():
 doc=document();doc['nodes'][0]['shots'][0]['duration']=30
 with pytest.raises(HTTPException):compile_plan(doc,'dir')

def test_only_changed_shot_loses_its_input_fingerprint():
 doc=document();a=compile_plan(doc,'dir')
 doc['nodes'][0]['shots'][1]['prompt']='第二镜改为夜景'
 b=compile_plan(doc,'dir')
 assert a[0]['fingerprint']==b[0]['fingerprint']
 assert a[1]['fingerprint']!=b[1]['fingerprint']
 doc['nodes'][1]['text']='全片改为夜景'
 c=compile_plan(doc,'dir')
 assert all(x['fingerprint']!=y['fingerprint'] for x,y in zip(b,c))
 doc=document();doc['nodes'].append({'id':'other','kind':'storyboard','shots':[]});doc['edges'].append({'id':'x','source':'other','target':'dir'})
 with pytest.raises(HTTPException):compile_plan(doc,'dir')

def test_plan_owner_binding_snapshot_and_no_generation_on_preview(client,monkeypatch):
 monkeypatch.setattr(canvas_director,'ready',lambda:True);monkeypatch.setattr(video_backend,'configured',lambda:True)
 a=upload(client);doc=document();doc['nodes'][1]['video_assets']=[{k:a[k] for k in ['key','kind','name']}];cid,_=canvas(client,doc)
 plan=client.get('/api/v1/studio/canvases/'+cid+'/director-plan?node_id=dir');assert plan.status_code==200,plan.text
 value=plan.json();assert value['ready'] and value['shots'][0]['references'][0]['url'] and 'path' not in json.dumps(value)
 assert client.get('/api/v1/studio/canvases/'+cid+'/director-runs?node_id=dir').json()['items']==[]
 r=submit(client,cid);assert r.status_code==202,r.text
 ids=[x['job_id'] for x in r.json()['items']];assert len(ids)==2
 with db() as c:
  data=[json.loads(c.execute('SELECT input FROM video_jobs WHERE id=?',(j,)).fetchone()[0]) for j in ids]
  assert all(x['operation']=='director' and x['director_revision']==canvas_director.REVISION for x in data)
  assert data[0]['reference_paths'][0]!=data[1]['reference_paths'][0]
  assert all(__import__('pathlib').Path(x['reference_paths'][0]).is_file() for x in data)
 assert submit(client,cid).status_code==409
 client.post('/api/v1/logout');client.post('/api/v1/register',json={'username':'other_'+uuid.uuid4().hex[:8],'password':'fixture-password'})
 assert client.get('/api/v1/studio/canvases/'+cid+'/director-runs?node_id=dir').status_code==404

def test_batch_idempotency_cache_invalidation_and_deleted_output(client,monkeypatch):
 monkeypatch.setattr(canvas_director,'ready',lambda:True);monkeypatch.setattr(video_backend,'configured',lambda:True)
 cid,_=canvas(client,document());key=uuid.uuid4().hex
 first=submit(client,cid,request_id=key);assert first.status_code==202,first.text
 items=first.json()['items'];assert [x['id'] for x in submit(client,cid,request_id=key).json()['items']]==[x['id'] for x in items]
 assert submit(client,cid,request_id=key,shot_ids=['s1']).status_code==409
 with db() as c:
  for x in items:
   p=ROOT/'video/jobs'/x['job_id']/'video.mp4';p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'fixture-video')
   c.execute("UPDATE video_jobs SET state='succeeded',stage='done',output=? WHERE id=?",(str(p),x['job_id']))
 again=submit(client,cid);assert again.status_code==202,again.text
 assert [x['job_id'] for x in again.json()['items']]==[x['job_id'] for x in items]
 (ROOT/'video/jobs'/items[0]['job_id']/'video.mp4').unlink()
 changed=submit(client,cid,shot_ids=['s1']);assert changed.status_code==202,changed.text
 assert changed.json()['items'][0]['job_id']!=items[0]['job_id']
 assert submit(client,cid,version=0).status_code==409

def test_readiness_and_selection_validation(client,monkeypatch):
 monkeypatch.setattr(canvas_director,'ready',lambda:False);cid,_=canvas(client,document())
 assert submit(client,cid).status_code==503
 monkeypatch.setattr(canvas_director,'ready',lambda:True);monkeypatch.setattr(video_backend,'configured',lambda:True)
 assert submit(client,cid,shot_ids=['missing']).status_code==422
 assert submit(client,cid,shot_ids=['s1','s1']).status_code==422
 doc=document();doc['nodes'].append({'id':'v','kind':'video_generator'});doc['edges'].append({'id':'bad','source':'dir','target':'v'})
 c=client.post('/api/v1/studio/canvases',json={'title':'bad'}).json()['id']
 assert client.put('/api/v1/studio/canvases/'+c,json={'version':0,'title':'bad','document':doc}).status_code==422

def test_director_graph_uses_upstream_node_and_actual_reference_indices(tmp_path):
 from app.director_bridge import build_graph
 loaders={k:{'class_type':'Loader','inputs':{}} for k in ('model','clip','video_vae','audio_vae')}
 for n in ('reference','start_end'):(tmp_path/(n+'.json')).write_text(json.dumps(loaders))
 schemas={'MiniMaxH3Director':{'input':{'required':{'task_type':[['t2v — text','i2v — image','fl2v — frames','r2v — reference'],{}]}}}}
 g=build_graph(tmp_path,schemas,'参考图1与参考图2',None,None,['a.png','b.png'],864,480,5,42,'private')
 assert g['director']['class_type']=='MiniMaxH3Director'
 assert g['group']['inputs']['prompt']=='<Picture 1>与<Picture 2>'
 assert g['group']['inputs']['ref_images.ref_image_1']==['ref1',0]
 assert g['director']['inputs']['r2v_groups']==['group',0] and g['92']['inputs']['video']==['video',0]
