import asyncio
import io
import json
import secrets
import shutil
import subprocess
import pytest
from PIL import Image
from fastapi.testclient import TestClient
from app import main, creative_agent as agent, lyrics_agent, agent_finish, video_backend

BASE='/api/v1/agent/plans'

def register(client):
    assert client.post('/api/v1/register',json={'username':'agent'+secrets.token_hex(5),'password':'example-test-password'}).status_code==201

@pytest.fixture
def client(monkeypatch):
    async def idle(*args):
        await asyncio.sleep(3600)
    monkeypatch.setattr(main,'attempts',{})
    monkeypatch.setattr(video_backend,'configured',lambda: True)
    monkeypatch.setattr(video_backend.image_backend,'configured',lambda: True)
    monkeypatch.setattr(video_backend,'worker',idle)
    with TestClient(main.app,headers={'X-Music-Client':'web'}) as client:
        register(client)
        yield client

def create(c,**opts):
    r=c.post(BASE,json=dict(request='蓝色保温杯',mode='commerce',count=2)|opts)
    assert r.status_code==200,r.text
    return r.json()

def pic():
    out=io.BytesIO()
    Image.new('RGB',(128,160),'navy').save(out,'PNG')
    return out.getvalue()

def upload(c):
    return c.post('/api/v1/video/references',files={'file':('cup.png',pic(),'image/png')}).json()['id']

def test_plan_privacy_and_model(client,monkeypatch):
    aid=upload(client)
    p=create(client,reference=aid)
    assert '128' in p['analysis']
    url=BASE+'/'+p['id']
    assert client.post(url+'/run',json=dict(version=1,target='shell')).status_code==422
    assert client.post(BASE,json=dict(mode='film',request='x',provider='cloud')).status_code==422
    async def fake(config,messages):
        assert config['mode']=='local'
        data=messages[-1]['content']
        assert data[1]['image_url']['url'].startswith('data:image/jpeg')
        assert p['plan']['title'] in data[0]['text']
        return {k:p['plan'][k] for k in ('images','shots','concept','title','style','subject')},{'model':'local-test'}
    monkeypatch.setattr(lyrics_agent.provider,'complete',fake)
    assert len(create(client,vision=True,reference=aid,previous=p['id'],provider='local')['history'])==2
    register(client)
    assert client.get(url).status_code==404
    assert client.post(url+'/run',json=dict(version=1)).status_code==404
    assert client.post(BASE,json=dict(mode='film',request='x',reference=aid)).status_code==404
    assert client.get(BASE).json()==[]

@pytest.mark.parametrize('mode',['commerce','film','canvas'])
def test_graph_run_cancel(client,mode):
    p=create(client,mode=mode,reference=upload(client))
    url=BASE+'/'+p['id']
    cid=client.post(url+'/canvas',json={'version':1}).json()['id']
    with main.db() as db:
        doc=json.loads(db.execute('SELECT document FROM studio_canvases WHERE id=?',(cid,)).fetchone()[0])
        if mode!='canvas':
            from app.canvas_video import compile_video
            assert compile_video(doc,'shot1')
            assert len([e for e in doc['edges'] if e['target']=='merge'])==2
    assert client.post(url+'/run',json={'version':1}).status_code==202
    assert client.post(url+'/run',json={'version':1}).status_code==409
    assert client.post(url+'/cancel',json={'version':2}).json()['steps'][0]['state']=='canceled'

def test_queue_and_reuse(client):
    p=create(client)
    url=BASE+'/'+p['id']
    state=client.post(url+'/run',json={'version':1}).json()
    for step in p['steps']:
        current=next(x for x in state['steps'] if x['state']=='queued')
        assert current['key']==step['key']
        jid=current['id']
        path=main.ROOT/(jid+'.png')
        path.write_bytes(pic())
        with main.db() as db:
            val=json.loads(db.execute('SELECT input FROM video_jobs WHERE id=?',(jid,)).fetchone()[0])
            if current['key'].startswith('shot'):
                assert len(val['reference_paths'])==1
            db.execute("UPDATE video_jobs SET state='succeeded',output=? WHERE id=?",(str(path),jid))
        agent.tick(main.ROOT,main.db)
        state=client.get(url).json()
    assert state['state']=='succeeded'
    cid=client.post(url+'/canvas',json=dict(version=2)).json()['id']
    doc=client.get('/api/v1/studio/canvases/'+cid).json()['document']
    from app.canvas_concat import compile_concat
    from app.canvas_video import compile_video
    assert len(compile_concat(doc,'merge')['clips'])==2
    assert compile_video(doc,'shot0')
    assert next(n for n in doc['nodes'] if n['id']=='image0')['resource'].startswith('generated:')
    state['plan']['shots'][1]['prompt']='新镜头'
    edit=client.put(url,json=dict(version=2,plan=state['plan'])).json()
    assert [s['key'] for s in edit['steps'] if 'url' not in s]==['shot1','finish']
    redo=client.post(url+'/run',json=dict(version=3,target='shot1')).json()
    assert redo['steps'][-2]['state']=='queued'
    assert redo['steps'][-3]['id']==state['steps'][-3]['id']

@pytest.mark.skipif(not shutil.which('ffmpeg'),reason='requires ffmpeg')
def test_render(tmp_path):
    source=tmp_path/'test.mp4'
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=blue:s=320x180:d=1','-y',str(source)],check=True)
    dest=tmp_path/'out.mp4'
    data=dict(voice='off',seed=42,music='auto',music_file=None,inputs=[source,source],captions=True,
              shots=[dict(dialogue='测试字幕',duration=5)]*2)
    agent_finish.render(data,dest,tmp_path,None)
    assert dest.stat().st_size>1000


@pytest.mark.parametrize('provider',['cloud','local'])
def test_provider_contract(client,monkeypatch,provider):
    import httpx
    client.put('/api/v1/lyrics-agent/settings',json=dict(api_key='example-cloud',model='deepseek-flash'))
    monkeypatch.setenv('LYRICS_LOCAL_BASE_URL','http://127.0.0.1:8822/v1')
    monkeypatch.setenv('LYRICS_LOCAL_MODEL','local-model')
    monkeypatch.setenv('LYRICS_LOCAL_API_KEY','example-local')
    async def reply(self,url,headers,json):
        assert url==('https://api.deepseek.com/chat/completions' if provider=='cloud' else 'http://127.0.0.1:8822/v1/chat/completions')
        assert headers['Authorization']=='Bearer example-'+provider
        assert json['model']==('deepseek-flash' if provider=='cloud' else 'local-model')
        assert 'data:image' not in str(json)
        import json as encoder
        script=dict(title='瓷韵',concept='清晨',style='暖色',subject='杯子',images=['主图'],shots=[])
        text=encoder.dumps(script)
        return httpx.Response(200,json={'choices':[{'message':{'content':text},'finish_reason':'stop'}]})
    monkeypatch.setattr(httpx.AsyncClient,'post',reply)
    result=create(client,mode='canvas',provider=provider,reference=upload(client))
    assert result['plan']['title']=='瓷韵'
    assert 'example-' not in str(result)

def test_failure_does_not_skip_or_duplicate(client):
    state=create(client,mode='film')
    url=BASE+'/'+state['id']
    first=client.post(url+'/run',json={'version':1}).json()['steps'][0]['id']
    agent.tick(main.ROOT,main.db)
    with main.db() as db:
        db.execute("UPDATE video_jobs SET state='failed',error='模拟故障' WHERE id=?",(first,))
    agent.tick(main.ROOT,main.db)
    state=client.get(url).json()
    assert state['state']=='failed' and '模拟故障' in state['error']
    assert not any('id' in step for step in state['steps'][1:])
    retry=client.post(url+'/run',json={'version':2}).json()
    assert retry['steps'][0]['id']!=first
    assert client.post(url+'/cancel',json={'version':3}).status_code==200
