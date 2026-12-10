import asyncio,io,json,secrets,uuid
from pathlib import Path
from fastapi.testclient import TestClient
import pytest
from app.main import app,db,ROOT
from app import video_backend

@pytest.fixture
def client(monkeypatch):
    async def idle(*args):await asyncio.sleep(3600)
    monkeypatch.setattr(video_backend,'worker',idle)
    with TestClient(app,client=('studio-'+secrets.token_hex(3),51000)) as client:
        assert client.get('/api/v1/studio/canvases').status_code==401
        client.headers.update({'X-Music-Client':'web'})
        name='studio_'+secrets.token_hex(4)
        assert client.post('/api/v1/register',json={'username':name,'password':'studio-test-password'}).status_code==201
        yield client

def upload(client):
    from PIL import Image
    content=io.BytesIO();Image.new('RGB',(32,32),'#91a8b7').save(content,'PNG')
    response=client.post('/api/v1/studio/assets',files={'file':('scene.png',content.getvalue(),'image/png')})
    assert response.status_code==201,response.text
    return response.json()


@pytest.mark.parametrize('endpoint',['/api/v1/video/references','/api/v1/studio/assets'])
def test_image_upload_30mb_boundary_and_pixel_guard(client,endpoint):
    from PIL import Image
    stream=io.BytesIO();Image.new('RGB',(32,32),'#91a8b7').save(stream,'PNG')
    # Padding keeps the fixture cheap while exercising real multipart byte limits.
    content=stream.getvalue();limit=30*1024*1024
    response=client.post(endpoint,files={'file':('large.png',content+b'\0'*(limit-len(content)),'image/png')})
    assert response.status_code==201,response.text
    url=response.json().get('url')
    assert len(client.get(url).content)<1024  # Re-encoding strips original padding.
    oversized=client.post(endpoint,files={'file':('too-large.png',content+b'\0'*(limit+1-len(content)),'image/png')})
    assert oversized.status_code==413 and '30MB' in oversized.json()['detail']
    stream=io.BytesIO();Image.new('RGB',(5000,4100),'#91a8b7').save(stream,'PNG')
    pixels=client.post(endpoint,files={'file':('too-many-pixels.png',stream.getvalue(),'image/png')})
    assert pixels.status_code==422 and '像素' in pixels.json()['detail']

def test_canvas_persistence_conflict_validation_and_owner(client):
    canvas=client.post('/api/v1/studio/canvases',json={'title':'庭院故事'});assert canvas.status_code==201
    cid=canvas.json()['id'];initial=client.get('/api/v1/studio/canvases/'+cid).json()
    assert initial['document']=={'guide':None,'nodes':[],'edges':[],'pan_x':0,'pan_y':0,'zoom':1}
    value={'title':'庭院场景','version':0,'document':{'nodes':[{'id':'note-1','kind':'note','x':-300,'y':700,'width':320,'text':'<script>不会执行</script> 一个庭院里的故事'}],'pan_x':-50,'pan_y':90,'zoom':.8}}
    saved=client.put('/api/v1/studio/canvases/'+cid,json=value);assert saved.status_code==200 and saved.json()['version']==1
    restored=client.get('/api/v1/studio/canvases/'+cid).json();assert restored['document']['nodes'][0]['text']==value['document']['nodes'][0]['text']
    assert restored['document']['pan_x']==-50 and restored['document']['zoom']==.8
    assert client.put('/api/v1/studio/canvases/'+cid,json=value).status_code==409
    assert client.get('/api/v1/studio/canvases?q=庭院').json()['total']==1
    assert client.get('/api/v1/studio/canvases?q=别的').json()['total']==0
    for document in [{'nodes':[{'id':'bad','kind':'image','resource':'https://example.com/image.png'}]}, {'nodes':[{'id':'same'},{'id':'same'}]}, {'nodes':[],'zoom':100}, {'nodes':[{'id':'node','width':2}]}]:
        assert client.put('/api/v1/studio/canvases/'+cid,json={'title':'test','version':1,'document':document}).status_code==422
    client.post('/api/v1/logout');client.post('/api/v1/register',json={'username':'other_'+secrets.token_hex(4),'password':'studio-test-password'})
    assert client.get('/api/v1/studio/canvases').json()['total']==0
    assert client.get('/api/v1/studio/canvases/'+cid).status_code==404
    assert client.put('/api/v1/studio/canvases/'+cid,json=value).status_code==404
    assert client.delete('/api/v1/studio/canvases/'+cid).status_code==404


def test_canvas_sizes_persist_and_legacy_nodes_remain_valid(client):
    cid=client.post('/api/v1/studio/canvases',json={'title':'尺寸测试'}).json()['id']
    body={'title':'尺寸测试','version':0,'document':{'nodes':[{'id':'n1','kind':'note','width':430,'height':390,'text':'保留字号'}]}}
    assert client.put('/api/v1/studio/canvases/'+cid,json=body).status_code==200
    restored=client.get('/api/v1/studio/canvases/'+cid).json()['document']['nodes'][0]
    assert (restored['width'],restored['height'],restored['text'])==(430,390,'保留字号')
    for height in (0,119,1601,'bad'):
        body['version']=1;body['document']['nodes'][0]['height']=height
        assert client.put('/api/v1/studio/canvases/'+cid,json=body).status_code==422
    body['document']['nodes'][0].pop('height');body['version']=1
    assert client.put('/api/v1/studio/canvases/'+cid,json=body).status_code==200
    assert client.get('/api/v1/studio/canvases/'+cid).json()['document']['nodes'][0]['height'] is None

def test_owned_library_canvas_media_and_editor_reference_copy(client):
    asset=upload(client);key=asset['key'];assert 'path' not in asset and asset['kind']=='image'
    assert client.get(asset['url']).headers['content-type']=='image/png'
    assert client.get(asset['url']+'?download=true').headers['content-disposition'].startswith('attachment')
    assert client.get('/api/v1/studio/assets?kind=image').json()['total']==1
    assert client.get('/api/v1/studio/assets?kind=video').json()['total']==0
    assert client.get('/api/v1/studio/assets?q=scene').json()['items'][0]['key']==key
    source,aid=key.split(':');ref=client.post('/api/v1/studio/assets/'+source+'/'+aid+'/reference')
    assert ref.status_code==201
    assert ref.json()['asset_id']!=aid
    assert client.get('/api/v1/video/references/'+ref.json()['asset_id']).status_code==200
    cid=client.post('/api/v1/studio/canvases',json={}).json()['id']
    body={'title':'测试画境','version':0,'document':{'nodes':[{'id':'image-1','kind':'image','resource':key,'x':123,'y':456}]}}
    assert client.put('/api/v1/studio/canvases/'+cid,json=body).status_code==200
    result=client.get('/api/v1/studio/canvases/'+cid).json();assert result['document']['nodes'][0]['asset']['key']==key
    assert 'path' not in json.dumps(result)
    mismatch={'title':'test','version':1,'document':{'nodes':[{'id':'bad','kind':'video','resource':key}]}}
    assert client.put('/api/v1/studio/canvases/'+cid,json=mismatch).status_code==422
    client.post('/api/v1/logout');client.post('/api/v1/register',json={'username':'other_'+secrets.token_hex(4),'password':'studio-test-password'})
    assert client.get('/api/v1/studio/assets').json()['total']==0
    assert client.get(asset['url']).status_code==404
    assert client.post('/api/v1/studio/assets/'+source+'/'+aid+'/reference').status_code==404
    other=client.post('/api/v1/studio/canvases',json={}).json()['id']
    assert client.put('/api/v1/studio/canvases/'+other,json=body).status_code==404

def test_deleted_asset_placeholder_and_canvas_deletion_preserve_source(client):
    asset=upload(client);cid=client.post('/api/v1/studio/canvases',json={}).json()['id']
    body={'title':'素材场景','version':0,'document':{'nodes':[{'id':'media-1','kind':'image','resource':asset['key']}]}}
    assert client.put('/api/v1/studio/canvases/'+cid,json=body).status_code==200
    assert client.delete('/api/v1/studio/canvases/'+cid).status_code==200
    assert client.get(asset['url']).status_code==200
    assert client.get('/api/v1/studio/canvases/'+cid).status_code==404
    cid=client.post('/api/v1/studio/canvases',json={}).json()['id'];client.put('/api/v1/studio/canvases/'+cid,json=body)
    with db() as con:path=Path(con.execute('SELECT path FROM studio_assets WHERE id=?',(asset['key'].split(':')[1],)).fetchone()['path'])
    path.unlink()
    assert client.get('/api/v1/studio/canvases/'+cid).json()['document']['nodes'][0]['asset'] is None
    body['version']=1;assert client.put('/api/v1/studio/canvases/'+cid,json=body).status_code==200
    assert client.post('/api/v1/studio/assets',files={'file':('bad.png',b'not an image','image/png')}).status_code==422
