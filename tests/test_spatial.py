import asyncio,json,secrets
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from app.main import app,db
from app import spatial_backend as spatial,video_backend,lyrics_agent
from app.spatial_scene import Scene,Actor,Vec,pose,procedural

@pytest.fixture
def client(monkeypatch):
    async def idle(*args):await asyncio.sleep(3600)
    monkeypatch.setattr(video_backend,'worker',idle)
    with TestClient(app,client=('spatial-'+secrets.token_hex(3),51000)) as c:
        c.headers.update({'X-Music-Client':'web'})
        assert c.post('/api/v1/register',json={'username':'space_'+secrets.token_hex(4),'password':'spatial-test-password'}).status_code==201
        yield c

def create(client):
    cid=client.post('/api/v1/studio/canvases',json={}).json()['id']
    response=client.put('/api/v1/studio/canvases/'+cid,json={'title':'白模测试','version':0,'document':{'nodes':[{'id':'space','kind':'spatial','text':''}]}})
    assert response.status_code==200,response.text
    return '/api/v1/studio/canvases/'+cid+'/spatial/space'

def test_scene_schema_motion_and_template():
    scene=procedural('人物从庭院门口走向池塘，俯拍，8秒');assert scene.duration==8
    actor=next(o for o in scene.objects if o.kind=='person');at,yaw,swing=pose(actor,0,8);assert at['z']==-2.5
    assert pose(actor,1,8)[0]['z']==1.5
    for value in [{'duration':120},{'camera':{'path':[]}},{'objects':[{'id':'x','name':'bad','position':{'x':float('nan')}}]},{'python':'print(1)'},{'objects':[{'id':'x','name':'one'},{'id':'x','name':'two'}]}]:
        with pytest.raises(ValidationError):Scene.model_validate(value)

def test_persistence_version_plan_owner_and_snapshot(client,monkeypatch):
    base=create(client);initial=client.get(base).json();assert initial['version']==0 and initial['geometry']['person']
    scene=initial['scene'];scene['title']='人物走位';scene['duration']=2;scene['fps']=12;scene['resolution']='480P'
    assert client.put(base,json={'version':0,'scene':scene}).status_code==200
    assert client.put(base,json={'version':0,'scene':scene}).status_code==409
    assert client.get(base).json()['scene']['title']=='人物走位'
    draft=client.post(base+'/plan',json={'prompt':'固定镜头，人物站在池塘旁，4秒'}).json()['scene']
    assert draft['duration']==4 and len(draft['camera']['path'])==1
    assert client.get(base).json()['scene']['duration']==2  # Drafts do not overwrite.
    monkeypatch.setattr(spatial,'blender_path',lambda:'/trusted/blender');monkeypatch.setattr(spatial.shutil,'which',lambda _: '/trusted/ffmpeg')
    body={'version':1,'request_id':'b'*32};response=client.post(base+'/render',json=body);assert response.status_code==202,response.text
    jid=response.json()['id'];assert client.post(base+'/render',json=body).json()['id']==jid
    with db() as con:
        row=con.execute('SELECT input FROM video_jobs WHERE id=?',(jid,)).fetchone();snapshot=json.loads(row['input'])
    assert snapshot['operation']=='spatial' and snapshot['scene']['title']=='人物走位'
    assert client.post('/api/v1/video/jobs/'+jid+'/regenerate').status_code==409
    assert client.get(base+'/project').status_code==404
    client.post('/api/v1/logout');client.post('/api/v1/register',json={'username':'other_'+secrets.token_hex(4),'password':'spatial-test-password'})
    assert client.get(base).status_code==404
    assert client.put(base,json={'version':1,'scene':scene}).status_code==404
    assert client.post(base+'/render',json=body).status_code==404
    assert client.get('/api/v1/video/jobs/'+jid).status_code==404

def test_ai_scene_validation_never_executes_code(client,monkeypatch):
    base=create(client)
    async def invalid(*args):return {'python':'arbitrary code'},{}
    monkeypatch.setattr(lyrics_agent.provider,'complete',invalid)
    response=client.post(base+'/plan',json={'prompt':'一个人在庭院里行走','mode':'ai'})
    assert response.status_code==502
    assert client.get(base).json()['version']==0
    async def valid(*args):return procedural('树旁的人物走动').model_dump(),{'model':'fixture'}
    monkeypatch.setattr(lyrics_agent.provider,'complete',valid)
    response=client.post(base+'/plan',json={'prompt':'树旁的人物走动','mode':'ai'})
    assert response.status_code==200 and 'fixture' in response.json()['source']
