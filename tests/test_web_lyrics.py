import asyncio,json
import pytest
from fastapi.testclient import TestClient
from app import main
from app.yue2_request import native_request

@pytest.fixture
def client(monkeypatch):
    async def idle():await asyncio.Event().wait()
    monkeypatch.setattr(main,'worker',idle)
    import app.yue2_backend as b
    monkeypatch.setattr(b,'require_ready',lambda root:None)
    with TestClient(main.app) as c:
        c.post('/api/v1/login',json={'password':'test-secret'}).raise_for_status()
        c.headers['X-Music-Client']='web'
        yield c

def test_pure_modes_have_no_abc_and_keep_original_modes(client):
    c=client;pid=c.post('/api/v1/projects',json={'name':'lyrics-web'}).json()['id']
    for mode,cot in [('lyrics_full','full'),('lyrics_off','off')]:
        body={'project_id':pid,'type':'generate_yue2','yue2_mode':mode,'lyrics':'[Verse]\n我见过你','prompt':'singing','seed':42}
        h={'Idempotency-Key':'pure-test-'+mode}
        r=c.post('/api/v1/jobs',json=body,headers=h);assert r.status_code==202,r.text
        assert c.post('/api/v1/jobs',json=body,headers=h).json()==r.json()
        data=c.get('/api/v1/jobs/'+r.json()['id']).json()['input']
        request=native_request(data,r.json()['id']);assert request['cot']==cot and 'abc' not in request
        assert data['score_inspection'] is None and request['lyrics']==body['lyrics']
        assert c.post('/api/v1/jobs',json={**body,'abc':'stale score'}).status_code==422
    assert c.post('/api/v1/jobs',json={**body,'yue2_mode':'off'}).status_code==422
    assert c.post('/api/v1/jobs',json={**body,'yue2_mode':'full'}).status_code==422
    assert c.post('/api/v1/jobs',json={**body,'type':'generate_song'}).status_code==202
    jobs=c.get('/api/v1/projects/'+pid).json()['jobs']
    assert any(j['mode_label']=='YuE2 纯歌词直接生成（B）' for j in jobs)

def test_project_delete_is_recoverable_cancels_queue_and_blocks_retry(client):
    c=client;pid=c.post('/api/v1/projects',json={'name':'delete-web'}).json()['id']
    job=c.post('/api/v1/jobs',json={'project_id':pid,'type':'generate_song','lyrics':'我见过'}).json()['id']
    with main.db() as con:
        con.execute("INSERT INTO assets VALUES (?,?,?,?,?,?)",('trash-asset',pid,'原稿','unused','source',1))
    assert c.delete('/api/v1/projects/'+pid).json()['recoverable']
    assert pid not in [p['id'] for p in c.get('/api/v1/projects').json()]
    assert c.get('/api/v1/projects/'+pid).status_code==404
    assert c.get('/api/v1/jobs/'+job).json()['state']=='canceled'
    assert c.post('/api/v1/jobs/'+job+'/retry').status_code==404
    assert c.post('/api/v1/jobs',json={'project_id':pid,'type':'generate_song'}).status_code==404
    assert pid in [p['id'] for p in c.get('/api/v1/project-trash').json()]
    assert c.post('/api/v1/projects/'+pid+'/restore').json()['jobs_restarted'] is False
    assert len(c.get('/api/v1/projects/'+pid).json()['assets'])==1
    with main.db() as con:con.execute("UPDATE jobs SET state='running' WHERE id=?",(job,))
    assert c.delete('/api/v1/projects/'+pid).status_code==409
    assert c.get('/api/v1/projects/'+pid).status_code==200
