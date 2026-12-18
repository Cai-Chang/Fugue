import asyncio,io,json,secrets
from pathlib import Path
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from app.main import app
from app import video_backend as vb
from app.h3_bridge import build_graph
from app.video_references import infer_bindings

@pytest.mark.parametrize('prompt,expected',[
    ('@图1作为整个视频的首帧，@图2中的角色在池塘边站立，最后结尾以@图3为尾帧',['first','reference','last']),
    ('首帧使用@图1，人物参考用@图2，尾帧为@图3',['first','reference','last']),
    ('@图1作为尾帧，@图2作为首帧，@图3用于人物造型',['last','first','reference']),
    ('@图2中的人物站在池塘边',[None,'reference',None]),
    ('不要@图1作为首帧，@图2作为首帧，最后以@图3为尾帧',[None,'first','last']),
])
def test_text_defines_roles_instead_of_client_dropdown(prompt,expected):
    references=[vb.Reference(asset_id=f'{i:032x}',tag='图'+str(i),role='first') for i in range(1,4)]
    roles={r['tag']:r['role'] for r in infer_bindings(prompt,references)}
    assert [roles.get(r.tag) for r in references]==expected

@pytest.mark.parametrize('prompt',[
    '@图1作为首帧，@图2作为首帧',
    '@图1作为首帧，@图1作为尾帧',
    '@图1和@图2作为首帧',
    '@图1在画面里，首帧怎么安排',
    '@图9作为首帧',
])
def test_conflicting_or_ambiguous_role_instructions_rejected(prompt):
    refs=[vb.Reference(asset_id=f'{i:032x}',tag='图'+str(i)) for i in range(1,4)]
    with pytest.raises(HTTPException):infer_bindings(prompt,refs)

def test_native_graph_combines_references_and_both_keyframes(tmp_path):
    graph={'condition':{'inputs':{},'class_type':'MiniMaxH3ReferenceToVideo'},'guider':{'inputs':{}},'noise':{'inputs':{}},'92':{'inputs':{}},'reference_0':{}}
    (tmp_path/'reference.json').write_text(json.dumps(graph))
    result=build_graph(tmp_path,'镜头描述','first.png','last.png',['ref.png'],864,480,5,42,'fugue')
    assert result['condition']['inputs']['ref_images.ref_image_0']==['reference_0',0]
    assert result['first_guide']['inputs']['frame_idx']==0
    assert result['last_guide']['inputs']['frame_idx']==-1
    assert result['last_guide']['inputs']['positive']==['first_guide',0]
    assert result['guider']['inputs']['conditioning']==['last_guide',0]

def test_tail_only_does_not_duplicate_tail_as_first(tmp_path):
    graph={'condition':{'inputs':{'first_frame':['first',0],'last_frame':['last',0]}},'first':{},'last':{},'guider':{'inputs':{}},'noise':{'inputs':{}},'92':{'inputs':{}}}
    (tmp_path/'start_end.json').write_text(json.dumps(graph))
    result=build_graph(tmp_path,'尾帧测试',None,'tail.png',[],864,480,5,42,'fugue')
    assert 'first' not in result and 'first_frame' not in result['condition']['inputs']
    assert result['condition']['inputs']['last_frame']==['last',0]

def test_mentions_and_roles_resolve_to_specific_assets():
    ids=[secrets.token_hex(16) for _ in range(3)]
    body=vb.VideoRequest(prompt='@图1作为整个视频的首帧，@图3中的角色在池塘边站立，最后结尾以@图2为尾帧',references=[vb.Reference(asset_id=ids[0],tag='图1'),vb.Reference(asset_id=ids[1],tag='图2'),vb.Reference(asset_id=ids[2],tag='图3')])
    result=vb.prepare(body,lambda aid:'/private/'+aid+'.png')
    assert result['first'].endswith(ids[0]+'.png') and result['last'].endswith(ids[1]+'.png')
    assert result['reference_paths']==['/private/'+ids[2]+'.png']
    assert result['compiled_prompt']=='首帧画面作为整个视频的首帧，参考图1中的角色在池塘边站立，最后结尾以尾帧画面为尾帧'
    assert result['workflow']=='reference'
    with pytest.raises(HTTPException):vb.prepare(vb.VideoRequest(prompt='缺失@图4'),lambda _:None)
    body.prompt='@图1作为首帧，@图2作为首帧'
    with pytest.raises(HTTPException):vb.prepare(body,lambda _:None)

def test_video_endpoints_auth_assets_validation_and_cancel(monkeypatch):
    from PIL import Image
    monkeypatch.setattr(vb,'configured',lambda:False)
    async def idle_worker(*args):await asyncio.sleep(3600)
    monkeypatch.setattr(vb,'worker',idle_worker)
    image=io.BytesIO();Image.new('RGB',(24,24),'blue').save(image,'PNG')
    with TestClient(app) as client:
        assert client.get('/api/v1/video/jobs').status_code==401
        client.headers.update({'X-Music-Client':'web'})
        for name in ['video_'+secrets.token_hex(4),'other_'+secrets.token_hex(4)]:
            assert client.post('/api/v1/register',json={'username':name,'password':'example-test-password'}).status_code==201
            if name.startswith('video_'):
                uploaded=client.post('/api/v1/video/references',files={'file':('image.png',image.getvalue(),'image/png')},headers={'X-Music-Client':'web'})
                assert uploaded.status_code==201,uploaded.text
                aid=uploaded.json()['id']
                assert client.get('/api/v1/video/references/'+aid).status_code==200
                assert client.post('/api/v1/video/references',files={'file':('bad.png',b'not an image','image/png')},headers={'X-Music-Client':'web'}).status_code==422
            else:
                assert client.get('/api/v1/video/references/'+aid).status_code==404
                monkeypatch.setattr(vb,'configured',lambda:True)
                assert client.post('/api/v1/video/jobs',json={'prompt':'@图1作为首帧','references':[{'asset_id':aid,'tag':'图1','role':'first'}]},headers={'X-Music-Client':'web'}).status_code==404
                assert client.post('/api/v1/video/jobs',json={'prompt':'test','resolution':'2K'},headers={'X-Music-Client':'web'}).status_code==503
                monkeypatch.setattr(vb,'highres_ready',lambda:True)
                hd=client.post('/api/v1/video/jobs',json={'prompt':'test','resolution':'2K'},headers={'X-Music-Client':'web'});assert hd.status_code==202
                assert client.post('/api/v1/video/jobs/'+hd.json()['id']+'/cancel',headers={'X-Music-Client':'web'}).status_code==200
                created=client.post('/api/v1/video/jobs',json={'prompt':'test'},headers={'X-Music-Client':'web'})
                assert created.status_code==202
                jid=created.json()['id']
                assert client.post('/api/v1/video/jobs/'+jid+'/cancel',headers={'X-Music-Client':'web'}).status_code==200
                assert client.get('/api/v1/video/jobs/'+jid).json()['state']=='canceled'
                assert client.get('/api/v1/video/jobs/'+jid+'/output').status_code==404


def test_history_and_regeneration_preserve_snapshot_and_owner(monkeypatch):
    from app.main import db
    from PIL import Image
    monkeypatch.setattr(vb,'configured',lambda:True)
    async def idle_worker(*args):await asyncio.sleep(3600)
    monkeypatch.setattr(vb,'worker',idle_worker)
    image=io.BytesIO();Image.new('RGB',(16,16),'green').save(image,'PNG')
    with TestClient(app) as client:
        assert client.get('/api/v1/video/history').status_code==401
        client.headers.update({'X-Music-Client':'web'})
        assert client.post('/api/v1/register',json={'username':'history_'+secrets.token_hex(4),'password':'example-test-password'}).status_code==201
        aid=client.post('/api/v1/video/references',files={'file':('test.png',image.getvalue(),'image/png')}).json()['id']
        body={'prompt':'@图1作为首帧，池塘边的微风','seed':7,'references':[{'asset_id':aid,'tag':'图1'}]}
        source=client.post('/api/v1/video/jobs',json=body).json()['id']
        with db() as con:
            con.execute("UPDATE video_jobs SET state='succeeded',stage='生成完成',output='/unchanged/video.mp4' WHERE id=?",(source,))
            snapshot=json.loads(con.execute('SELECT input FROM video_jobs WHERE id=?',(source,)).fetchone()['input'])
        history=client.get('/api/v1/video/history?q=池塘&state=succeeded&limit=1').json()
        assert history['total']==1 and history['items'][0]['id']==source
        assert client.get('/api/v1/video/history?offset=1&limit=1').json()['items']==[]
        assert client.get('/api/v1/video/history?q=nonexistent').json()['total']==0
        assert client.get('/api/v1/video/history?limit=99').status_code==422
        regenerated=client.post('/api/v1/video/jobs/'+source+'/regenerate')
        assert regenerated.status_code==202,regenerated.text
        new=regenerated.json()['id'];assert new!=source
        with db() as con:
            result=json.loads(con.execute('SELECT input FROM video_jobs WHERE id=?',(new,)).fetchone()['input'])
            assert con.execute('SELECT output FROM video_jobs WHERE id=?',(source,)).fetchone()['output']=='/unchanged/video.mp4'
        assert result['seed']!=snapshot['seed'] and result['regenerate_of']==source
        assert {k:v for k,v in result.items() if k not in ('seed','regenerate_of')}=={k:v for k,v in snapshot.items() if k!='seed'}
        assert client.get('/api/v1/video/history?state=running').json()['total']==1
        assert client.post('/api/v1/video/jobs/'+source+'/regenerate').status_code==409
        assert client.post('/api/v1/video/jobs/'+new+'/regenerate').status_code==409
        assert client.get('/api/v1/video/jobs/'+new+'/poster').status_code==404
        client.post('/api/v1/video/jobs/'+new+'/cancel')
        assert client.get('/api/v1/video/history?state=canceled').json()['total']==1
        client.post('/api/v1/logout')
        client.post('/api/v1/register',json={'username':'history_other_'+secrets.token_hex(4),'password':'example-test-password'})
        assert client.get('/api/v1/video/history').json()['total']==0
        for suffix in ['', '/poster','/output']:
            assert client.get('/api/v1/video/jobs/'+source+suffix).status_code==404
        assert client.post('/api/v1/video/jobs/'+source+'/regenerate').status_code==404


def test_reference_removal_replacement_and_historical_isolation(monkeypatch):
    from app.main import db
    from PIL import Image
    monkeypatch.setattr(vb,'configured',lambda:True)
    async def idle_worker(*args):await asyncio.sleep(3600)
    monkeypatch.setattr(vb,'worker',idle_worker)
    with TestClient(app,client=('reference-test',50000)) as client:
        client.headers.update({'X-Music-Client':'web'})
        client.post('/api/v1/register',json={'username':'refs_'+secrets.token_hex(4),'password':'example-test-password'})
        def upload(color):
            image=io.BytesIO();Image.new('RGB',(20,20),color).save(image,'PNG')
            return client.post('/api/v1/video/references',files={'file':(color+'.png',image.getvalue(),'image/png')}).json()['id']
        first,discarded,last=upload('red'),upload('green'),upload('blue')
        with db() as con:discarded_path=Path(con.execute('SELECT path FROM video_assets WHERE id=?',(discarded,)).fetchone()['path'])
        assert client.delete('/api/v1/video/references/'+discarded).json()=={'removed':True,'retained_for_history':False}
        assert not discarded_path.exists()
        with db() as con:assert not con.execute('SELECT 1 FROM video_assets WHERE id=?',(discarded,)).fetchone()
        assert client.get('/api/v1/video/references/'+discarded).status_code==404
        replacement=upload('yellow')
        body={'prompt':'@图1作为首帧，@图2中的人物，最后以@图3为尾帧','references':[{'asset_id':first,'tag':'图1'},{'asset_id':replacement,'tag':'图2'},{'asset_id':last,'tag':'图3'}]}
        created=client.post('/api/v1/video/jobs',json=body);assert created.status_code==202,created.text
        jid=created.json()['id']
        with db() as con:
            saved=json.loads(con.execute('SELECT input FROM video_jobs WHERE id=?',(jid,)).fetchone()['input'])
            paths={row['id']:row['path'] for row in con.execute('SELECT * FROM video_assets WHERE id IN (?,?,?)',(first,replacement,last))}
        assert saved['first']==paths[first] and saved['last']==paths[last]
        assert saved['reference_paths']==[paths[replacement]]
        assert discarded not in json.dumps(saved) and str(discarded_path) not in json.dumps(saved)
        # Removing an image from the editor cannot mutate an accepted snapshot.
        assert client.delete('/api/v1/video/references/'+replacement).json()=={'removed':True,'retained_for_history':True}
        assert client.get('/api/v1/video/references/'+replacement).status_code==404
        assert Path(paths[replacement]).exists()
        assert client.post('/api/v1/video/interpret',json=body).status_code==404
        client.post('/api/v1/video/jobs/'+jid+'/cancel')
        assert client.post('/api/v1/video/jobs',json=body).status_code==404
        regenerated=client.post('/api/v1/video/jobs/'+jid+'/regenerate');assert regenerated.status_code==202
        with db() as con:
            retry=json.loads(con.execute('SELECT input FROM video_jobs WHERE id=?',(regenerated.json()['id'],)).fetchone()['input'])
        assert retry['reference_paths']==saved['reference_paths'] and retry['references']==saved['references']
        client.post('/api/v1/video/jobs/'+regenerated.json()['id']+'/cancel')
        # Explicitly loading history creates editable copies with new identities.
        copies=client.post('/api/v1/video/jobs/'+jid+'/references');assert copies.status_code==200,copies.text
        restored=copies.json()['references']
        assert [ref['tag'] for ref in restored]==['图1','图2','图3']
        assert not {ref['asset_id'] for ref in restored}&{first,replacement,last}
        for ref in restored:assert client.get('/api/v1/video/references/'+ref['asset_id']).status_code==200
        assert client.delete('/api/v1/video/references/'+restored[1]['asset_id']).json()['retained_for_history'] is False
        client.post('/api/v1/logout')
        client.post('/api/v1/register',json={'username':'refs_other_'+secrets.token_hex(4),'password':'example-test-password'})
        client.delete('/api/v1/video/references/'+first)
        with db() as con:assert not con.execute('SELECT id FROM video_removed_assets WHERE id=?',(first,)).fetchone()
        assert client.post('/api/v1/video/jobs/'+jid+'/references').status_code==404
