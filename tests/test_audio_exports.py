import asyncio,time
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from app import main,audio_exports

@pytest.fixture
def client(monkeypatch):
    async def idle():await asyncio.Event().wait()
    monkeypatch.setattr(main,'worker',idle);main.attempts.clear()
    with TestClient(main.app) as c:
        c.headers['X-Music-Client']='web';c.post('/api/v1/register',json={'username':'mp3_owner_'+main.identifier()[:8],'password':'music-mp3-123'}).raise_for_status();yield c
    main.attempts.clear()

def test_historical_audio_cache_and_ownership(client,monkeypatch):
    c=client;pid=c.post('/api/v1/projects',json={'name':'MP3 download'}).json()['id']
    path=main.ROOT/'assets/mp3-source.wav';path.write_bytes(b'original wav bytes')
    aid=main.asset_record(pid,path,'歌曲.wav','audio');calls=[]
    def encode(source,target):calls.append(source);target.write_bytes(b'ID3'+b'x'*200)
    monkeypatch.setattr(audio_exports,'encode_mp3',encode)
    r=c.get('/api/v1/assets/'+aid+'/download?format=mp3');assert r.status_code==200,r.text
    assert r.headers['content-type']=='audio/mpeg' and 'mp3' in r.headers['content-disposition']
    assert c.get('/api/v1/assets/'+aid+'/download?format=mp3').content==r.content and len(calls)==1
    assert c.get('/api/v1/assets/'+aid+'/download').content==b'original wav bytes'
    assert path.read_bytes()==b'original wav bytes'
    assert c.get('/api/v1/assets/'+aid+'/download?format=exe').status_code==422
    text=main.ROOT/'assets/mp3-nonaudio.txt';text.write_text('private');tid=main.asset_record(pid,text,'input.txt','source')
    assert c.get('/api/v1/assets/'+tid+'/download?format=mp3').status_code==422
    c.post('/api/v1/logout').raise_for_status();c.post('/api/v1/register',json={'username':'mp3_other','password':'music-mp3-456'}).raise_for_status()
    assert c.get('/api/v1/assets/'+aid+'/download?format=mp3').status_code==404 and len(calls)==1

def test_parallel_requests_share_one_export(client,monkeypatch):
    c=client;pid=c.post('/api/v1/projects',json={'name':'parallel'}).json()['id']
    path=main.ROOT/'assets/mp3-parallel.wav';path.write_bytes(b'original')
    aid=main.asset_record(pid,path,'parallel.wav','audio');calls=[]
    def encode(source,target):calls.append(source);time.sleep(.02);target.write_bytes(b'ID3'+b'x'*200)
    monkeypatch.setattr(audio_exports,'encode_mp3',encode)
    async def run():return await asyncio.gather(*(audio_exports.ensure_mp3(aid) for _ in range(4)))
    result=asyncio.run(run());assert len(calls)==1 and len({x['id'] for x in result})==1

def test_export_failure_keeps_original_downloadable(client,monkeypatch):
    c=client;pid=c.post('/api/v1/projects',json={'name':'failed export'}).json()['id']
    path=main.ROOT/'assets/mp3-fail.wav';path.write_bytes(b'safe original')
    aid=main.asset_record(pid,path,'safe.wav','audio')
    def fail(source,target):raise HTTPException(503,'MP3暂不可用')
    monkeypatch.setattr(audio_exports,'encode_mp3',fail)
    assert c.get('/api/v1/assets/'+aid+'/download?format=mp3').status_code==503
    assert c.get('/api/v1/assets/'+aid+'/download').content==b'safe original'
