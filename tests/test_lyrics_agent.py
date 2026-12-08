import asyncio,json,stat
import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from app import main,lyrics_agent as la


@pytest.fixture
def client(monkeypatch):
    async def idle():await asyncio.Event().wait()
    monkeypatch.setattr(main,'worker',idle);main.attempts.clear()
    with TestClient(main.app) as c:
        c.headers['X-Music-Client']='web'
        c.post('/api/v1/login',json={'password':'test-secret'}).raise_for_status()
        yield c
    main.attempts.clear()


def project(c):return c.post('/api/v1/projects',json={'name':'lyrics agent test'}).json()['id']


def sample():return {'title':'风会回答','sections':[{'type':'Verse','lines':['灯火依然为你明亮','Let the wind reply']},{'type':'Chorus','lines':['风会回答','风会回答']},{'type':'Verse','lines':['今夜仍然星光闪亮']},{'type':'Chorus','lines':['风会回答','风会回答']}]}


def test_format_preserves_repeated_chinese_english_and_title(client):
    pid=project(client)
    r=client.post(f'/api/v1/projects/{pid}/lyrics-agent',json={'mode':'format','source':'## 《风会回答》\n**主歌1**\\\n灯火依然为你明亮\\\nLet the wind reply\n**副歌**\n风会回答\n风会回答'})
    assert r.status_code==200,r.text
    assert r.json()['title']=='风会回答'
    assert r.json()['lyrics']=='[Verse 1]\n灯火依然为你明亮\nLet the wind reply\n\n[Chorus]\n风会回答\n风会回答'
    assert client.post(f'/api/v1/projects/{pid}/lyrics-agent',json={'mode':'format','source':''}).status_code==422
    assert client.get('/api/v1/projects/'+pid).json()['versions']==[]


def test_config_no_key_disclosure_and_account_isolation(client):
    key='sk-test-secret-never-return'
    r=client.put('/api/v1/lyrics-agent/settings',json={'api_key':key})
    assert r.status_code==200 and r.json()['key_configured'] and key not in r.text
    r=client.put('/api/v1/lyrics-agent/settings',json={'api_key':key*100})
    assert r.status_code==422 and key not in r.text
    client.put('/api/v1/lyrics-agent/settings',json={'api_key':''}).raise_for_status()
    assert client.get('/api/v1/lyrics-agent/settings').json()['key_configured']
    client.post('/api/v1/logout')
    client.post('/api/v1/register',json={'username':'lyrics_private','password':'private-pass-123'}).raise_for_status()
    assert not client.get('/api/v1/lyrics-agent/settings').json()['key_configured']
    pid=project(client)
    client.post('/api/v1/logout');client.post('/api/v1/login',json={'password':'test-secret'})
    # Admin can read projects, but does not inherit the owner's key.
    client.put('/api/v1/lyrics-agent/settings',json={'clear_key':True}).raise_for_status()
    assert not client.get('/api/v1/lyrics-agent/settings').json()['key_configured']


def test_model_json_generation_rejects_changes_and_does_not_save(client,monkeypatch):
    pid=project(client)
    async def complete(*args):return sample(),{'model':'test-deepseek','usage':{'total_tokens':123}}
    monkeypatch.setattr(la.provider,'complete',complete)
    r=client.post(f'/api/v1/projects/{pid}/lyrics-agent',json={'theme':'风与思念'})
    assert r.status_code==200 and r.json()['title']=='风会回答'
    assert '[Chorus]' in r.json()['lyrics'] and r.json()['usage']['total_tokens']==123
    assert not client.get('/api/v1/projects/'+pid).json()['versions']
    r=client.post(f'/api/v1/projects/{pid}/lyrics-agent',json={'mode':'format','use_model':True,'source':'[Verse 1]\n不许漏掉这句'})
    assert r.status_code==502 and '改词' in r.text
    assert client.post(f'/api/v1/projects/{pid}/lyrics-agent',json={'theme':''}).status_code==422


def test_fresh_theme_does_not_inherit_open_song_even_from_old_clients(client,monkeypatch):
    pid=project(client);captured=[]
    async def complete(config,messages):
        captured.append(json.loads(messages[-1]['content']))
        song=sample();song['title']='梧桐下的毕业照'
        return song,{'model':'test-provider'}
    monkeypatch.setattr(la.provider,'complete',complete)
    body={'mode':'generate','theme':'大学校园','title':'风会回答','source':'旧歌里没说完的话','style':'folk'}
    for _ in range(2):
        r=client.post(f'/api/v1/projects/{pid}/lyrics-agent',json=body)
        assert r.status_code==200 and r.json()['title']=='梧桐下的毕业照'
    assert len(captured)==2  # each click calls the provider; no fixed cached song
    assert all(v=={'mode':'generate','theme':'大学校园','style':'folk'} for v in captured)
    assert la.model_input(la.LyricsRequest(mode='format',source='保留的歌词',title='已有歌名',theme='无关主题'))=={'mode':'format','source':'保留的歌词','title':'已有歌名'}


@pytest.mark.parametrize('heading,kind',[
    ('主歌A','Verse'),('主歌 B','Verse'),('Verse 2','Verse'),('主歌二','Verse'),
    ('副歌（重复）','Chorus'),('Chorus (repeat)','Chorus'),('副歌（重复2次）','Chorus'),
    ('尾副歌','Chorus'),('尾声副歌','Chorus'),('Final Chorus','Chorus'),
    ('尾奏念白','Outro'),('尾声念白','Outro'),('尾奏','Outro'),
])
def test_imported_section_variants_are_metadata_not_sung_words(heading,kind):
    song,_=la.parse_existing('['+heading+']\n风会回答32.1')
    assert len(song.sections)==1 and song.sections[0].type==kind
    assert la.words(song)=='风会回答321'
    assert '32.1' in la.render(song)


def test_format_model_receives_normalized_headers_and_preserves_decimal_and_repeats(client,monkeypatch):
    pid=project(client)
    source='[主歌A]\n第一句\n[主歌B]\n第二句\n[副歌（重复）]\n三十二也要保留32.1\n[尾副歌]\n三十二也要保留32.1\n[尾奏念白]\n专业的事 安静地做'
    captured=[]
    async def complete(config,messages):
        request=json.loads(messages[-1]['content']);captured.append(request)
        song,_=la.parse_existing(request['source'],request['title'])
        return song.model_dump(),{'model':'fixture-format'}
    monkeypatch.setattr(la.provider,'complete',complete)
    r=client.post(f'/api/v1/projects/{pid}/lyrics-agent',json={'mode':'format','source':source,'use_model':True})
    assert r.status_code==200,r.text
    assert r.json()['lyrics'].count('三十二也要保留32.1')==2 and '[Outro]' in r.json()['lyrics']
    assert '[主歌A]' not in captured[0]['source'] and '[Verse 1]' in captured[0]['source']
    assert '[副歌（重复）]' not in captured[0]['source']


def test_lyrical_words_are_not_stripped_as_headings_and_real_edits_still_rejected(client,monkeypatch):
    song,_=la.parse_existing('[Verse]\n主歌里的你\n副歌唱到天亮')
    assert song.sections[0].lines==['主歌里的你','副歌唱到天亮']
    pid=project(client)
    async def complete(*args):return {'title':'测试','sections':[{'type':'Chorus','lines':['我见过你在三十二点一']}]},{'model':'fixture'}
    monkeypatch.setattr(la.provider,'complete',complete)
    r=client.post(f'/api/v1/projects/{pid}/lyrics-agent',json={'mode':'format','source':'[尾副歌]\n我见过你在32.1','use_model':True})
    assert r.status_code==502 and '原文片段' in r.text and '模型片段' in r.text


def test_ownership_and_local_not_ready(client,monkeypatch):
    client.post('/api/v1/logout');client.post('/api/v1/register',json={'username':'lyrics_owner','password':'owner-pass-123'})
    pid=project(client)
    client.post('/api/v1/logout');client.post('/api/v1/register',json={'username':'lyrics_other','password':'other-pass-123'})
    assert client.post(f'/api/v1/projects/{pid}/lyrics-agent',json={'mode':'format','source':'不可读取'}).status_code==404
    monkeypatch.delenv('LYRICS_LOCAL_BASE_URL',raising=False)
    client.put('/api/v1/lyrics-agent/settings',json={'mode':'local'})
    r=client.post('/api/v1/lyrics-agent/test')
    assert r.status_code==503 and '预留' in r.text
    assert not la.active


def test_provider_transport_contract_sanitizes_errors(monkeypatch):
    requests=[]
    async def handler(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200,json={'model':'deepseek-flash','choices':[{'finish_reason':'stop','message':{'content':json.dumps(sample())}}],'usage':{'total_tokens':100}})
    real=httpx.AsyncClient
    monkeypatch.setattr(la.httpx,'AsyncClient',lambda **kw:real(transport=httpx.MockTransport(handler),**kw))
    result,meta=asyncio.run(la.provider.complete({'mode':'cloud','model':'deepseek-flash','api_key':'hidden'},[{'role':'user','content':'json'}]))
    assert result['title']=='风会回答' and requests[0]['response_format']=={'type':'json_object'}
    assert requests[0]['thinking']=={'type':'disabled'}
    async def bad(request):return httpx.Response(401,text='hidden-secret-upstream-body')
    monkeypatch.setattr(la.httpx,'AsyncClient',lambda **kw:real(transport=httpx.MockTransport(bad),**kw))
    with pytest.raises(HTTPException) as e:asyncio.run(la.provider.complete({'mode':'cloud','model':'deepseek-flash','api_key':'hidden'},[]))
    assert e.value.status_code==502 and 'hidden' not in e.value.detail


def test_title_is_job_snapshot_and_export_name(client):
    pid=project(client)
    content={'ppq':480,'bpm':72,'notes':[],'issues':[],'lyrics':'[Verse 1]\n风会回答','title':'风会回答'}
    vid=client.post('/api/v1/projects/'+pid+'/score-versions',json={'content':content}).json()['id']
    jid=client.post('/api/v1/jobs',json={'project_id':pid,'type':'generate_song','score_version_id':vid}).json()['id']
    content['title']='后来改名';client.post('/api/v1/projects/'+pid+'/score-versions',json={'content':content}).raise_for_status()
    job=next(j for j in client.get('/api/v1/projects/'+pid).json()['jobs'] if j['id']==jid)
    assert job['song_title']=='风会回答'
    assert la.title_text('../不合法\\名字:*?')=='..不合法名字'


def test_invalid_json_truncation_and_concurrent_guard(client,monkeypatch):
    async def complete(*args):raise HTTPException(502,'无效 JSON')
    monkeypatch.setattr(la.provider,'complete',complete)
    assert client.post('/api/v1/lyrics-agent/test').status_code==502
    assert not la.active
    with main.db() as c:uid=c.execute("select id from users where username='admin'").fetchone()['id']
    la.active.add(uid)
    try:assert client.post('/api/v1/lyrics-agent/test').status_code==409
    finally:la.active.discard(uid)


def test_yue2_keeps_native_paths_but_names_audio_with_title(client,monkeypatch):
    from app import yue2_backend as yue,audio_exports
    pid=project(client);jid=main.identifier()
    data={'title':'风会回答','yue2_mode':'lyrics_full'}
    with main.db() as c:
        c.execute('INSERT INTO jobs(id,project_id,type,state,stage,input,created,updated) VALUES (?,?,?,?,?,?,?,?)',(jid,pid,'generate_yue2','running','test',json.dumps(data),1,1))
        job=dict(c.execute('SELECT * FROM jobs WHERE id=?',(jid,)).fetchone())
    folder=main.ROOT/'assets'/jid;folder.mkdir()
    (folder/'completed.json').write_text(json.dumps({'truncated':{'audio':False}}))
    (folder/'YuE2_歌曲.wav').write_bytes(b'test-wave')
    (folder/'yue2-request.json').write_text('{}')
    monkeypatch.setattr(yue,'require_ready',lambda root:None)
    async def no_encode(aid):return None
    monkeypatch.setattr(audio_exports,'ensure_mp3',no_encode)
    asyncio.run(yue.execute(job))
    with main.db() as c:
        asset=c.execute('SELECT a.* FROM jobs j JOIN assets a ON a.id=j.asset_id WHERE j.id=?',(jid,)).fetchone()
    assert asset['name']=='风会回答.wav' and asset['path'].endswith('YuE2_歌曲.wav')


@pytest.mark.parametrize('choice',[
    {'finish_reason':'length','message':{'content':'{}'}},
    {'finish_reason':'stop','message':{'content':'not-json'}},
    {'finish_reason':'stop','message':{'content':'[]'}},
])
def test_provider_rejects_truncated_or_malformed_output(monkeypatch,choice):
    real=httpx.AsyncClient
    async def handler(request):return httpx.Response(200,json={'choices':[choice]})
    monkeypatch.setattr(la.httpx,'AsyncClient',lambda **kw:real(transport=httpx.MockTransport(handler),**kw))
    with pytest.raises(HTTPException) as e:asyncio.run(la.provider.complete({'mode':'cloud','model':'deepseek-flash','api_key':'fixture'},[]))
    assert e.value.status_code==502
