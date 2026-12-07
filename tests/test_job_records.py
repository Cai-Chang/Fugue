import asyncio,json
import pytest
from fastapi.testclient import TestClient
from app import main
from app.job_progress import describe

def test_real_stage_progress_never_fakes_overall_percentage(tmp_path):
    j={'id':'abc','type':'generate_yue2','state':'running','stage':'生成音乐'}
    p=tmp_path/'assets/abc';p.mkdir(parents=True)
    (p/'progress.json').write_text(json.dumps({'phase':'semantic','current':5000,'total':None}))
    assert describe(j,tmp_path)['value'] is None
    (p/'progress.json').write_text(json.dumps({'phase':'nar','current':16,'total':32,'stage':'合成声学细节 16/32'}))
    assert describe(j,tmp_path)['value']==50
    assert describe(j,tmp_path)['stage']=='合成声学细节 16/32'
    assert describe(j,tmp_path)['detail'].endswith('非整首总进度')
    (p/'progress.json').write_text(json.dumps({'stage':'YuE2 解码音频 2/4'}))
    assert describe(j,tmp_path)['value']==50
    (p/'progress.json').write_text('{partial')
    assert describe(j,tmp_path)['determinate'] is False
    assert describe({**j,'state':'queued'},tmp_path)['phase']=='queued'
    assert describe({**j,'state':'needs_review'},tmp_path)['value']==100
    assert describe({**j,'state':'failed'},tmp_path)['value'] is None
    (p/'progress.json').write_text(json.dumps({'phase':'nar','current':90,'total':32}))
    assert describe(j,tmp_path)['determinate'] is False

@pytest.fixture
def client(monkeypatch):
    async def idle():await asyncio.Event().wait()
    monkeypatch.setattr(main,'worker',idle);main.attempts.clear()
    with TestClient(main.app) as c:
        c.headers['X-Music-Client']='web';c.post('/api/v1/register',json={'username':'records_owner','password':'record-test-123'}).raise_for_status();yield c
    main.attempts.clear()

def test_record_delete_restore_preserves_files_and_enforces_ownership(client):
    c=client;pid=c.post('/api/v1/projects',json={'name':'record delete'}).json()['id']
    jid=c.post('/api/v1/jobs',json={'project_id':pid,'type':'generate_song'}).json()['id']
    assert c.delete('/api/v1/jobs/'+jid).status_code==409
    with main.db() as con:con.execute("UPDATE jobs SET state='running' WHERE id=?",(jid,))
    assert c.delete('/api/v1/jobs/'+jid).status_code==409
    path=main.ROOT/'assets/keep-record.wav';path.write_bytes(b'keep wav')
    aid=main.asset_record(pid,path,'keep.wav','audio')
    with main.db() as con:
        con.execute("UPDATE jobs SET state='needs_review',asset_id=? WHERE id=?",(aid,jid))
        con.execute('INSERT INTO job_assets VALUES(?,?,?)',(jid,aid,'mix'))
    assert c.get('/api/v1/projects/'+pid).json()['jobs'][0]['progress']['value']==100
    assert c.delete('/api/v1/jobs/'+jid).json()['audio_files_deleted'] is False
    assert c.get('/api/v1/projects/'+pid).json()['jobs']==[]
    assert c.get('/api/v1/assets/'+aid+'/download').content==b'keep wav'
    assert c.get('/api/v1/projects/'+pid+'/job-trash').json()[0]['id']==jid
    c.post('/api/v1/logout').raise_for_status()
    c.post('/api/v1/register',json={'username':'records_other','password':'record-test-456'}).raise_for_status()
    for method,url in [('delete','/jobs/'+jid),('post','/jobs/'+jid+'/restore'),('get','/projects/'+pid+'/job-trash')]:
        assert getattr(c,method)('/api/v1'+url).status_code==404
    c.post('/api/v1/logout').raise_for_status();c.post('/api/v1/login',json={'username':'records_owner','password':'record-test-123'}).raise_for_status()
    assert c.post('/api/v1/jobs/'+jid+'/restore').json()['job_restarted'] is False
    assert c.get('/api/v1/projects/'+pid).json()['jobs'][0]['asset_id']==aid
    with main.db() as con:con.execute("UPDATE jobs SET state='canceled' WHERE id=?",(jid,))
    c.delete('/api/v1/jobs/'+jid).raise_for_status()
    assert c.post('/api/v1/jobs/'+jid+'/retry').status_code==409
