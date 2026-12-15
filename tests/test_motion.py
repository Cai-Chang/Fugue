import asyncio,io,json,secrets,time
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from app.main import app,db,ROOT
from app import video_backend,motion_backend as motion
from app.spatial_scene import procedural
from app.motion_bridge import build_graph

@pytest.fixture
def client(monkeypatch):
    async def idle(*args):await asyncio.sleep(3600)
    monkeypatch.setattr(video_backend,'worker',idle);monkeypatch.setattr(motion,'ready',lambda:True)
    with TestClient(app,client=('motion-'+secrets.token_hex(3),51000)) as c:
        c.headers.update({'X-Music-Client':'web'});assert c.post('/api/v1/register',json={'username':'motion_'+secrets.token_hex(4),'password':'motion-test-password'}).status_code==201
        yield c

def setup(client):
    cid=client.post('/api/v1/studio/canvases',json={}).json()['id'];scene=procedural('人在池塘旁行走，5秒');scene.resolution='480P'
    doc={'nodes':[{'id':'space','kind':'spatial'},{'id':'finish','kind':'motion_finish','text':'真实摄影，人物在池塘旁行走。'}],'edges':[{'id':'edge','source':'space','target':'finish'}]}
    r=client.put('/api/v1/studio/canvases/'+cid,json={'title':'白模测试','version':0,'document':doc});assert r.status_code==200,r.text
    client.get('/api/v1/studio/canvases/'+cid+'/spatial/space');client.put('/api/v1/studio/canvases/'+cid+'/spatial/space',json={'version':0,'scene':scene.model_dump()})
    jid=secrets.token_hex(16);now=time.time()
    with db() as con:
        user=con.execute('SELECT user_id FROM studio_canvases WHERE id=?',(cid,)).fetchone()[0]
        con.execute('INSERT INTO video_jobs(id,user_id,state,stage,input,created,updated) VALUES(?,?,?,?,?,?,?)',(jid,user,'succeeded','白模完成',json.dumps({'scene_version':1,'kind':'video','operation':'spatial','model':'blender-whitebox','prompt':'test','ratio':'16:9','resolution':'480P','duration':5,'references':[]}),now,now))
        con.execute('UPDATE spatial_scenes SET job_id=? WHERE canvas_id=?',(jid,cid))
    return cid,doc

def test_motion_graph_really_applies_patch_and_batch(tmp_path):
    graph={'model':{'class_type':'H3ReferenceModelLoader','inputs':{}},'condition':{'inputs':{'ref_images.ref_image_0':['old',0]}},'reference_0':{},'guider':{'inputs':{'model':['model',0]}},'schedule':{'inputs':{'model':['model',0]}},'noise':{'inputs':{}},'92':{'inputs':{}}}
    (tmp_path/'reference.json').write_text(json.dumps(graph));manifest={'width':864,'height':480,'model_frames':124}
    result=build_graph(tmp_path,'prompt',['person.png'],manifest,'fugue-motion-'+'b'*32,1,42,'out')
    assert result['motion_apply']['inputs']['control_video']==['depth_frames',0]
    assert result['motion_apply']['inputs']['strength']==1
    assert result['guider']['inputs']['model']==['motion_apply',0] and result['schedule']['inputs']['model']==['motion_apply',0]
    assert result['condition']['inputs']['ref_images.ref_image_0']==['reference_0',0]
    assert result['depth_frames']['inputs']['count']==124

def test_control_preview_snapshot_idempotency_and_missing_dependency(client):
    cid,doc=setup(client);path='/api/v1/studio/canvases/'+cid;body={'node_id':'finish','version':1,'request_id':'a'*32}
    r=client.post(path+'/motion-controls',json=body);assert r.status_code==202,r.text;jid=r.json()['id']
    assert client.post(path+'/motion-controls',json=body).json()['id']==jid
    with db() as con:value=json.loads(con.execute('SELECT input FROM video_jobs WHERE id=?',(jid,)).fetchone()[0])
    assert value['scene']['duration']==5 and value['operation']=='motion_controls'
    assert client.get(path+'/motion-runs').json()['items'][0]['job_id']==jid
    assert client.post(path+'/motion-finish',json=body|{'request_id':'b'*32}).status_code==422
    assert client.get('/api/v1/studio/motion-controls/'+jid+'/download').status_code==404
    assert client.post('/api/v1/video/jobs/'+jid+'/regenerate').status_code==409

def test_scene_change_invalidates_preview_and_other_user_denied(client):
    cid,doc=setup(client);path='/api/v1/studio/canvases/'+cid;body={'node_id':'finish','version':1,'request_id':'c'*32}
    r=client.post(path+'/motion-controls',json=body);jid=r.json()['id'];folder=ROOT/'video/jobs'/jid;folder.mkdir(parents=True);(folder/'video.mp4').write_bytes(b'test');(folder/'manifest.json').write_text('{}');(folder/'frames').mkdir()
    with db() as con:con.execute("UPDATE video_jobs SET state='succeeded',output=? WHERE id=?",(str(folder/'video.mp4'),jid))
    doc['nodes'][1]['motion_settings']={'depth_far':60};assert client.put(path,json={'title':'x','version':1,'document':doc}).status_code==200
    response=client.post(path+'/motion-finish',json=body|{'version':2,'control_id':jid,'request_id':'d'*32});assert response.status_code==409 and '改变' in response.json()['detail']
    client.post('/api/v1/logout');client.post('/api/v1/register',json={'username':'other_'+secrets.token_hex(4),'password':'motion-test-password'})
    assert client.get(path+'/motion-runs').status_code==404
    assert client.post(path+'/motion-controls',json=body).status_code==404
    assert client.get('/api/v1/studio/motion-controls/'+jid+'/manifest').status_code==404
    assert client.get('/api/v1/studio/motion-controls/'+jid+'/download').status_code==404

def test_preview_and_asset_snapshots_survive_reference_removal(client):
    from PIL import Image
    cid,doc=setup(client);path='/api/v1/studio/canvases/'+cid;body={'node_id':'finish','version':1,'request_id':'e'*32}
    control=client.post(path+'/motion-controls',json=body).json()['id'];folder=ROOT/'video/jobs'/control;folder.mkdir(parents=True);(folder/'video.mp4').write_bytes(b'test');(folder/'manifest.json').write_text('{}');(folder/'frames').mkdir();(folder/'frames/00001.png').write_bytes(b'depth')
    with db() as con:con.execute("UPDATE video_jobs SET state='succeeded',output=? WHERE id=?",(str(folder/'video.mp4'),control))
    image=io.BytesIO();Image.new('RGB',(32,32),'blue').save(image,'PNG');asset=client.post('/api/v1/studio/assets',files={'file':('ref.png',image.getvalue(),'image/png')}).json()
    doc['nodes'][1]['motion_refs']=[{'key':asset['key'],'role':'character','actor_id':'missing'}]
    assert client.put(path,json={'title':'x','version':1,'document':doc}).status_code==200
    response=client.post(path+'/motion-finish',json=body|{'version':2,'control_id':control,'request_id':'f'*32});assert response.status_code==422 and '人物绑定' in response.json()['detail']
    doc['nodes'][1]['motion_refs'][0]['actor_id']='obj2'
    # Resolve the actual stable person id, not an assumed array index.
    scene=client.get(path+'/spatial/space').json()['scene'];doc['nodes'][1]['motion_refs'][0]['actor_id']=next(o['id'] for o in scene['objects'] if o['kind']=='person')
    client.put(path,json={'title':'x','version':2,'document':doc});response=client.post(path+'/motion-finish',json=body|{'version':3,'control_id':control,'request_id':'1'*32});assert response.status_code==202,response.text
    with db() as con:
        value=json.loads(con.execute('SELECT input FROM video_jobs WHERE id=?',(response.json()['id'],)).fetchone()[0]);original=Path(con.execute('SELECT path FROM studio_assets WHERE id=?',(asset['key'].split(':')[1],)).fetchone()[0])
    original.unlink();assert Path(value['motion_refs'][0]['path']).is_file();assert Path(value['manifest_path']).parent!=folder
    assert '<Picture 1>' in value['compiled_prompt']

def test_capability_failure_never_submits_plain_h3(client,monkeypatch):
    cid,_=setup(client);monkeypatch.setattr(motion,'ready',lambda:False)
    response=client.post('/api/v1/studio/canvases/'+cid+'/motion-controls',json={'node_id':'finish','version':1,'request_id':'2'*32})
    assert response.status_code==503 and '未提交普通视频' in response.json()['detail']

def test_720p_source_accepted_without_overwriting_whitebox(client):
    cid,_=setup(client)
    with db() as con:
        row=con.execute('SELECT document FROM spatial_scenes WHERE canvas_id=?',(cid,)).fetchone();scene=json.loads(row[0]);scene['resolution']='720P'
        con.execute('UPDATE spatial_scenes SET document=? WHERE canvas_id=?',(json.dumps(scene),cid))
    response=client.post('/api/v1/studio/canvases/'+cid+'/motion-controls',json={'node_id':'finish','version':1,'request_id':'3'*32})
    assert response.status_code==202,response.text
    with db() as con:value=json.loads(con.execute('SELECT input FROM video_jobs WHERE id=?',(response.json()['id'],)).fetchone()[0])
    assert value['resolution']=='720P' and value['scene']['resolution']=='720P'
    assert client.get('/api/v1/studio/canvases/'+cid+'/spatial/space').json()['scene']['resolution']=='720P'

def test_pass_actor_and_native_crop():
    from app.spatial_scene import Scene,Actor,Vec,Camera
    actor=Actor(id='a',kind='person',name='A')
    scene=Scene(camera=Camera(path=[Vec(x=1,z=-4),Vec(x=1,z=4)]))
    script=motion.camera_script(scene,actor)
    assert script.index('背面',script.index('秒'))<script.index('侧面')<script.index('正面')
    assert motion.dimensions('16:9','720P')==(1280,720,1280,736)
    assert motion.dimensions('9:16','720P')==(720,1280,736,1280)

def test_trajectory_endpoints_and_seed(tmp_path):
    from app.motion_bridge import camera_graph
    path=tmp_path/'trajectory.jsonl'
    path.write_text('\n'.join(json.dumps({'camera':[[i]]}) for i in range(192)))
    graph=camera_graph({'prompt':'alley','seed':34},{'width':864,'height':480,'output_frames':192,'fov':55},path,'alley.png','preview')
    frames=json.loads(graph['camera']['inputs']['matrices'])
    assert len(frames)==81 and frames[0]==[[0]] and frames[-1]==[[191]]
    assert graph['sample']['inputs']['seed']==34 and graph['condition']['inputs']['camera_conditions']==['camera',0]

def test_no_reuse_of_depth_as_pose(client):
    cid,doc=setup(client)
    path='/api/v1/studio/canvases/'+cid
    body={'node_id':'finish','version':1,'request_id':'a'*32}
    control=client.post(path+'/motion-controls',json=body).json()['id']
    folder=ROOT/'video/jobs'/control
    folder.mkdir(parents=True)
    (folder/'video.mp4').write_bytes(b'test')
    with db() as con:con.execute("UPDATE video_jobs SET state='succeeded',output=? WHERE id=?",(str(folder/'video.mp4'),control))
    doc['nodes'][1]['motion_settings']={'mode':'pose'}
    assert client.put(path,json={'title':'x','version':1,'document':doc}).status_code==200
    resp=client.post(path+'/motion-finish',json=body|{'control_id':control,'version':2,'request_id':'b'*32})
    assert resp.status_code==409 and '重新生成' in resp.json()['detail']
