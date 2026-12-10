import json,secrets,time,uuid
from pathlib import Path
import pytest
from app.main import db,ROOT
from test_studio_workspace import client,upload
from test_gallery import completed,publish

def music(client):
    pid=client.post('/api/v1/projects',json={'name':'资产测试'}).json()['id']
    aid=str(uuid.uuid4());jid=str(uuid.uuid4());path=ROOT/'assets'/(aid+'.wav');path.write_bytes(b'RIFF-fixture')
    now=time.time()
    with db() as con:
        con.execute('INSERT INTO assets VALUES(?,?,?,?,?,?)',(aid,pid,'我的歌.wav',str(path),'audio',now))
        con.execute('INSERT INTO jobs(id,project_id,type,state,stage,input,asset_id,created,updated) VALUES(?,?,?,?,?,?,?,?,?)',(jid,pid,'generate','succeeded','已完成','{}',aid,now,now))
    return aid,path,pid,jid

def base(source,aid):return '/api/v1/asset-center/'+source+'/'+aid

def test_inventory_only_generated_and_no_derivative_duplicates(client):
    aid,path,pid,jid=music(client);image,_=completed(client);video,_=completed(client,'video');upload(client)
    derivative=str(uuid.uuid4());mp3=path.with_suffix('.mp3');mp3.write_bytes(b'mp3-cache')
    with db() as con:
        con.execute('INSERT INTO assets VALUES(?,?,?,?,?,?)',(derivative,pid,'我的歌.mp3',str(mp3),'audio',time.time()))
        con.execute('INSERT INTO asset_derivatives VALUES(?,?,?)',(aid,'mp3',derivative))
    result=client.get('/api/v1/asset-center').json()
    assert result['counts']=={'all':3,'music':1,'video':1,'image':1}
    assert len(client.get('/api/v1/asset-center?limit=1').json()['items'])==1
    assert client.get('/api/v1/asset-center?kind=music&q=我的歌').json()['total']==1
    assert str(ROOT) not in json.dumps(result) and 'path' not in json.dumps(result)
    assert client.get(base('music',aid)+'/content?download=true').content==path.read_bytes()
    assert 'attachment' in client.get(base('music',aid)+'/content?download=true').headers['content-disposition']
    assert client.get(base('generated',image)+'/content').headers['content-type']=='image/png'

@pytest.mark.parametrize('kind',['image','video','music'])
def test_trash_restore_purge_and_access_routes(client,kind):
    if kind=='music':
        aid,path,pid,jid=music(client);source='music';legacy='/api/v1/assets/'+aid+'/download';studio='/api/v1/studio/assets/music/'+aid+'/content'
    else:
        aid,path=completed(client,kind);source='generated';legacy='/api/v1/video/jobs/'+aid+'/output';studio='/api/v1/studio/assets/generated/'+aid+'/content'
    url=base(source,aid)
    assert client.delete(url+'/permanent').status_code==409
    assert client.delete(url).status_code==200 and path.is_file()
    assert client.get('/api/v1/asset-center').json()['total']==0
    assert client.get('/api/v1/asset-center?trash=true').json()['total']==1
    for endpoint in [url+'/content',legacy,studio]:assert client.get(endpoint).status_code==404,endpoint
    assert client.get('/api/v1/studio/assets').json()['total']==0
    if kind!='music':assert client.get('/api/v1/video/jobs/'+aid+'/poster').status_code==404
    assert client.post(url+'/restore').status_code==200
    assert client.get(legacy).status_code==200
    client.delete(url);assert client.delete(url+'/permanent').status_code==200 and not path.exists()
    assert client.get('/api/v1/asset-center?trash=true').json()['total']==0
    assert client.post(url+'/restore').status_code==404
    assert client.delete(url).status_code==404
    assert client.delete(url+'/permanent').status_code==200

def test_derivative_access_and_files_follow_original(client):
    aid,path,pid,jid=music(client);derivative=str(uuid.uuid4());mp3=path.with_suffix('.mp3');mp3.write_bytes(b'mp3-cache')
    with db() as con:
        con.execute('INSERT INTO assets VALUES(?,?,?,?,?,?)',(derivative,pid,'歌.mp3',str(mp3),'audio',time.time()))
        con.execute('INSERT INTO asset_derivatives VALUES(?,?,?)',(aid,'mp3',derivative))
    url=base('music',aid);client.delete(url)
    assert client.get('/api/v1/assets/'+derivative+'/download').status_code==404
    assert client.get('/api/v1/studio/assets/music/'+derivative+'/content').status_code==404
    assert client.get('/api/v1/studio/assets').json()['total']==0
    assert client.delete(url+'/permanent').status_code==200 and not mp3.exists()

def test_owner_isolation_and_csrf(client):
    aid,path=completed(client);url=base('generated',aid)
    assert client.delete(url,headers={'Origin':'http://evil.example'}).status_code==403
    client.post('/api/v1/logout');assert client.get('/api/v1/asset-center').status_code==401
    client.post('/api/v1/register',json={'username':'asset_'+secrets.token_hex(4),'password':'asset-test-password'})
    assert client.get('/api/v1/asset-center').json()['total']==0
    for endpoint,method in [(url,'delete'),(url+'/content','get'),(url+'/restore','post'),(url+'/permanent','delete')]:assert getattr(client,method)(endpoint).status_code==404
    assert path.is_file()

def test_running_generation_prevents_permanent_delete(client):
    aid,path=completed(client);url=base('generated',aid);client.delete(url)
    completed(client,state='running')
    assert client.delete(url+'/permanent').status_code==409 and path.exists()
    assert client.post(url+'/restore').status_code==200

def test_existing_public_copies_preserved_and_cannot_publish_trashed(client):
    aid,path=completed(client);post=publish(client,aid).json();url=base('generated',aid);client.delete(url)
    assert publish(client,aid).status_code==404
    assert client.delete(url+'/permanent').status_code==200
    assert client.get(post['url']).status_code==200
    assert client.delete('/api/v1/gallery/posts/'+post['id']).status_code==200

def test_missing_file_restore_rejected_and_purge_allowed(client):
    aid,path=completed(client);url=base('generated',aid);client.delete(url);path.unlink()
    assert client.post(url+'/restore').status_code==409
    assert client.delete(url+'/permanent').status_code==200

def test_deleted_project_music_remains_managed_in_asset_center(client):
    aid,path,pid,jid=music(client);client.delete('/api/v1/projects/'+pid)
    assert client.get('/api/v1/asset-center').json()['total']==1
    assert client.get(base('music',aid)+'/content?download=true').status_code==200

def test_purge_never_unlinks_outside_storage_root(client,tmp_path):
    aid,path=completed(client);outside=tmp_path/'outside.png';outside.write_bytes(b'untouched')
    with db() as con:con.execute('UPDATE video_jobs SET output=? WHERE id=?',(str(outside),aid))
    url=base('generated',aid);client.delete(url)
    assert client.delete(url+'/permanent').status_code==409 and outside.read_bytes()==b'untouched'

def test_project_outputs_hide_trashed_music_without_removing_history(client):
    aid,path,pid,jid=music(client);client.delete(base('music',aid))
    result=client.get('/api/v1/projects/'+pid).json()
    assert not result['assets'] and result['jobs'][0]['asset_id'] is None
    assert result['jobs'][0]['id']==jid
