import asyncio,hashlib,time
import pytest
from fastapi.testclient import TestClient
from app import main,accounts

@pytest.fixture
def client(monkeypatch):
    async def idle():await asyncio.Event().wait()
    monkeypatch.setattr(main,'worker',idle);main.attempts.clear()
    with TestClient(main.app) as c:
        c.headers['X-Music-Client']='web';yield c
    main.attempts.clear()

def test_register_login_validation_and_session_logout(client):
    c=client
    assert c.post('/api/v1/register',json={'username':'a','password':'short'}).status_code==422
    r=c.post('/api/v1/register',json={'username':'Fugue_One','password':'music-pass-123'});assert r.status_code==201,r.text
    assert c.get('/api/v1/me').json()=={'username':'fugue_one','role':'user'}
    with main.db() as con:
        row=con.execute("SELECT password_hash FROM users WHERE username='fugue_one'").fetchone()
        assert 'music-pass-123' not in row['password_hash'] and accounts.password_matches('music-pass-123',row['password_hash'])
    assert c.post('/api/v1/register',json={'username':'FUGUE_ONE','password':'different-pass'}).status_code==409
    c.post('/api/v1/logout').raise_for_status();assert c.get('/api/v1/me').status_code==401
    assert c.post('/api/v1/login',json={'username':'fugue_one','password':'wrong'}).status_code==401
    c.post('/api/v1/login',json={'username':'FUGUE_ONE','password':'music-pass-123'}).raise_for_status()
    assert c.get('/api/v1/me').json()['username']=='fugue_one'
    assert c.post('/api/v1/register',headers={'Origin':'http://evil.example'},json={'username':'third','password':'third-pass'}).status_code==403

def test_users_cannot_read_mutate_or_generate_from_other_projects(client):
    c=client
    c.post('/api/v1/register',json={'username':'owner_a','password':'music-pass-123'}).raise_for_status()
    pid=c.post('/api/v1/projects',json={'name':'private song'}).json()['id']
    score={'ppq':480,'bpm':72,'notes':[],'issues':[]}
    vid=c.post('/api/v1/projects/'+pid+'/score-versions',json={'content':score}).json()['id']
    jid=c.post('/api/v1/jobs',json={'project_id':pid,'type':'generate_song','lyrics':'我见过'}).json()['id']
    path=main.ROOT/'assets/private-test.txt';path.write_text('private')
    aid=main.asset_record(pid,path,'private.txt','source')
    c.post('/api/v1/logout').raise_for_status()
    c.post('/api/v1/register',json={'username':'owner_b','password':'music-pass-456'}).raise_for_status()
    assert pid not in [p['id'] for p in c.get('/api/v1/projects').json()]
    for url in [f'/projects/{pid}',f'/jobs/{jid}',f'/assets/{aid}/download',f'/versions/{vid}/midi']:
        assert c.get('/api/v1'+url).status_code==404,url
    for url in [f'/jobs/{jid}/cancel',f'/jobs/{jid}/retry',f'/projects/{pid}/restore']:
        assert c.post('/api/v1'+url).status_code==404,url
    assert c.delete('/api/v1/projects/'+pid).status_code==404
    assert c.post('/api/v1/jobs',json={'project_id':pid,'type':'generate_song'}).status_code==404
    own=c.post('/api/v1/projects',json={'name':'my music'}).json()['id']
    assert c.post('/api/v1/jobs',json={'project_id':own,'type':'generate_song','score_version_id':vid}).status_code==422
    assert c.put('/api/v1/engines/yue2',json={'enabled':False}).status_code==403
    with main.db() as con:assert con.execute('SELECT cancel FROM jobs WHERE id=?',(jid,)).fetchone()['cancel']==0
    c.post('/api/v1/logout').raise_for_status()
    c.post('/api/v1/login',json={'username':'owner_a','password':'music-pass-123'}).raise_for_status()
    c.delete('/api/v1/projects/'+pid).raise_for_status()
    assert pid in [p['id'] for p in c.get('/api/v1/project-trash').json()]
    c.post('/api/v1/logout').raise_for_status()
    c.post('/api/v1/login',json={'username':'owner_b','password':'music-pass-456'}).raise_for_status()
    assert pid not in [p['id'] for p in c.get('/api/v1/project-trash').json()]

def test_legacy_password_and_sessions_migrate_idempotently(client):
    c=client;c.post('/api/v1/login',json={'password':'test-secret'}).raise_for_status()
    assert c.get('/api/v1/me').json()=={'username':'admin','role':'admin'}
    pid=c.post('/api/v1/projects',json={'name':'legacy'}).json()['id']
    with main.db() as con:
        con.execute('DELETE FROM project_owners WHERE project_id=?',(pid,))
        token='legacy-test-token';digest=hashlib.sha256(token.encode()).hexdigest()
        con.execute('INSERT INTO sessions VALUES (?,?)',(digest,time.time()+60))
    main.initialize();main.initialize();c.cookies.set('music_session',token)
    assert c.get('/api/v1/projects/'+pid).status_code==200
    assert c.get('/api/v1/me').json()['role']=='admin'
    with main.db() as con:assert con.execute("SELECT count(*) AS n FROM users WHERE role='admin'").fetchone()['n']==1

def test_downgrade_revokes_registered_user_cookies(tmp_path):
    import sqlite3,json
    from deploy.rollback_v010 import restore_source
    root=tmp_path/'project';backup=root/'backups/previous';(backup/'app').mkdir(parents=True)
    (backup/'app/main.py').write_bytes(b'old')
    (backup/'source-manifest.json').write_text(json.dumps({'app/main.py':hashlib.sha256(b'old').hexdigest()}))
    (root/'app').mkdir();(root/'app/main.py').write_bytes(b'new');(root/'data').mkdir()
    with sqlite3.connect(root/'data/music.db') as c:
        c.executescript('CREATE TABLE users(id TEXT); CREATE TABLE sessions(token TEXT); INSERT INTO users VALUES ("keep"); INSERT INTO sessions VALUES ("revoke");')
    restore_source(root,backup)
    with sqlite3.connect(root/'data/music.db') as c:
        assert c.execute('SELECT count(*) FROM sessions').fetchone()[0]==0
        assert c.execute('SELECT id FROM users').fetchone()[0]=='keep'
