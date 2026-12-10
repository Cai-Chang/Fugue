import copy,io,json,secrets,time
import pytest
from test_studio_workspace import client,upload
from app.main import db

def create(client):
    cid=client.post('/api/v1/studio/canvases',json={'title':'分享测试'}).json()['id'];url='/api/v1/studio/canvases/'+cid
    doc={'nodes':[{'id':'story','kind':'note','text':'快照文字'}],'edges':[],'guide':{'open':True,'step':3,'skipped':False}}
    assert client.put(url,json={'title':'分享测试','version':0,'document':doc}).status_code==200
    return cid,url,doc

def link(client,url,**kwargs):
    r=client.post(url+'/share',json={'version':1,**kwargs});assert r.status_code==201,r.text
    sid,token=r.json()['url'].split('#')[1].split('.');return sid,{'X-Canvas-Share':token}

def test_share_snapshot_readonly_reissue_revoke_and_no_token_storage(client):
    cid,url,doc=create(client);sid,headers=link(client,url)
    public='/api/v1/canvas-shares/'+sid
    assert client.get(public).status_code==404
    assert client.get(public,headers={'X-Canvas-Share':'wrong'}).status_code==404
    doc['nodes'][0]['text']='后续编辑';assert client.put(url,json={'title':'新标题','version':1,'document':doc}).status_code==200
    read=client.get(public,headers=headers);assert read.status_code==200 and read.json()['title']=='分享测试' and read.json()['document']['nodes'][0]['text']=='快照文字'
    assert read.headers['cache-control']=='no-store'
    assert client.put(public,headers=headers,json={'document':doc}).status_code==405
    assert client.post(url+'/share',json={'version':1}).status_code==409
    with db() as con:
        row=con.execute('SELECT * FROM studio_canvas_shares WHERE id=?',(sid,)).fetchone();assert headers['X-Canvas-Share'] not in str(dict(row))
    new=client.post(url+'/share',json={'version':2});assert new.status_code==201
    assert client.get(public,headers=headers).status_code==404
    sid2,token2=new.json()['url'].split('#')[1].split('.');assert client.delete(url+'/share').status_code==200
    assert client.get('/api/v1/canvas-shares/'+sid2,headers={'X-Canvas-Share':token2}).status_code==404

def test_share_media_is_snapshot_scoped_owner_safe_and_anonymous(client):
    first=upload(client);second=upload(client);cid,url,doc=create(client)
    doc['nodes'] += [{'id':'photo','kind':'image','resource':first['key']}]
    assert client.put(url,json={'title':'分享测试','version':1,'document':doc}).status_code==200
    r=client.post(url+'/share',json={'version':2,'include_media':True});sid,token=r.json()['url'].split('#')[1].split('.');headers={'X-Canvas-Share':token};public='/api/v1/canvas-shares/'+sid
    client.post('/api/v1/logout');client.post('/api/v1/register',json={'username':'reader_'+secrets.token_hex(4),'password':'studio-test-password'})
    assert client.get(url).status_code==404 and client.delete(url+'/share').status_code==404
    shared=client.get(public,headers=headers);assert shared.status_code==200
    photo=shared.json()['document']['nodes'][1];assert 'resource' not in photo and photo['shared_media']==public+'/assets/photo'
    assert client.get(public+'/assets/photo',headers=headers).headers['content-type']=='image/png'
    assert client.get(public+'/assets/'+second['key'].split(':')[1],headers=headers).status_code==404
    assert client.get(first['url']).status_code==404  # Context must never leak into other requests.
    client.post('/api/v1/logout');assert client.get(public,headers=headers).status_code==200
    assert client.get(public+'/assets/photo',headers=headers).status_code==200
    assert client.get(public+'/assets/photo').status_code==404
    assert 'path' not in json.dumps(shared.json())

@pytest.mark.parametrize('mode',['expiry','deleted','no_media'])
def test_share_expiry_deletion_and_media_optout(client,mode):
    asset=upload(client);cid,url,doc=create(client);doc['nodes'].append({'id':'photo','kind':'image','resource':asset['key']})
    assert client.put(url,json={'title':'test','version':1,'document':doc}).status_code==200
    r=client.post(url+'/share',json={'version':2,'include_media':mode!='no_media'});sid,token=r.json()['url'].split('#')[1].split('.');headers={'X-Canvas-Share':token};public='/api/v1/canvas-shares/'+sid
    if mode=='expiry':
        with db() as con:con.execute('UPDATE studio_canvas_shares SET expires=? WHERE id=?',(time.time()-1,sid))
    if mode=='deleted':client.delete(url)
    if mode=='no_media':
        assert 'shared_media' not in client.get(public,headers=headers).json()['document']['nodes'][1]
        assert client.get(public+'/assets/photo',headers=headers).status_code==404
    else:assert client.get(public,headers=headers).status_code==404

def test_import_creates_new_canvas_preserves_guide_and_owned_assets(client):
    asset=upload(client);cid,url,doc=create(client);doc['nodes'].append({'id':'photo','kind':'image','resource':asset['key']})
    r=client.post('/api/v1/studio/canvas-imports',files={'file':('canvas.json',json.dumps({'title':'导入测试','document':doc}).encode(),'application/json')})
    assert r.status_code==201,r.text
    assert r.json()['id']!=cid and r.json()['warnings']==[]
    imported=client.get('/api/v1/studio/canvases/'+r.json()['id']).json();assert imported['document']['guide']==doc['guide'] and imported['document']['nodes'][1]['resource']==asset['key']
    assert client.get(url).json()['document']['nodes'][0]['text']=='快照文字'

def test_import_foreign_resources_placeholders_and_transactional_validation(client):
    asset=upload(client);client.post('/api/v1/logout');client.post('/api/v1/register',json={'username':'importer_'+secrets.token_hex(4),'password':'studio-test-password'})
    doc={'nodes':[{'id':'photo','kind':'image','resource':asset['key']},{'id':'render','kind':'image_generator','run_id':'a'*32}], 'edges':[{'id':'e','source':'photo','target':'render'}]}
    def submit(value):return client.post('/api/v1/studio/canvas-imports',files={'file':('canvas.json',json.dumps({'title':'test','document':value}).encode(),'application/json')})
    r=submit(doc);assert r.status_code==201 and len(r.json()['warnings'])==1
    restored=client.get('/api/v1/studio/canvases/'+r.json()['id']).json()['document'];assert restored['nodes'][0]['kind']=='note' and restored['nodes'][0]['resource'] is None and restored['edges']==[] and restored['nodes'][1]['run_id'] is None
    total=client.get('/api/v1/studio/canvases').json()['total']
    doc['nodes'][0]['resource']='https://evil.invalid/x';assert submit(doc).status_code==422
    assert client.get('/api/v1/studio/canvases').json()['total']==total
    assert client.post('/api/v1/studio/canvas-imports',files={'file':('bad.json',b'{bad','application/json')}).status_code==422
    assert client.post('/api/v1/studio/canvas-imports',files={'file':('big.json',b' '*(4*1024*1024+1),'application/json')}).status_code==413
