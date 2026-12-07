import asyncio,json
import pytest
from fastapi.testclient import TestClient
from app import main
from app.yue2_score import score_to_abc,inspect_abc,notation

def fixture_score():
    return {'ppq':480,'bpm':72,'key':'G Major','meter':[4,4],'issues':[],'sections':[{'start_tick':0,'name':'主歌'}],
      'notes':[{'id':'a','start_tick':240,'duration_tick':2400,'midi_pitch':66,'lyric':'我'},
               {'id':'b','start_tick':2640,'duration_tick':480,'midi_pitch':65,'lyric':'见'},
               {'id':'c','start_tick':3120,'duration_tick':240,'midi_pitch':72,'lyric':'过'}],
      'chords':[{'start_tick':0,'symbol':'G'},{'start_tick':960,'symbol':'D7'}]}

def test_native_roundtrip_keeps_notes_across_chords_and_barlines():
    score=fixture_score();r=score_to_abc(score);p=notation().parse_abc(r['abc'])
    assert [[float(t),m,float(d)] for t,m,d in p.voices['Vocal'].notes]==[[.5,66,5],[5.5,65,1],[6.5,72,.5]]
    assert len(p.voices['Vocal'].chords)==2 and p.bpm==72
    assert not p.voices['Ins'].notes
    assert r['inspection']['seconds']==pytest.approx(6.667,.001)
    melody=score_to_abc(score,'melody');assert not notation().parse_abc(melody['abc']).voices['Vocal'].chords
    with pytest.raises(ValueError,match='和弦'):inspect_abc(r['abc'],'melody')

def test_no_silent_quantization_or_long_score_truncation():
    score=fixture_score();score['notes'][0]['duration_tick']=2401
    with pytest.raises(ValueError):score_to_abc(score)
    score=fixture_score();score['notes']=[{'id':'long','start_tick':0,'duration_tick':250000,'midi_pitch':60,'lyric':'长'}]
    with pytest.raises(ValueError):score_to_abc(score)
    score['notes'][0]['duration_tick']=240000
    assert score_to_abc(score)['inspection']['seconds']==pytest.approx(416.667,.001)
    score['notes'][0]['duration_tick']=360000
    with pytest.raises(ValueError):score_to_abc(score)

def test_yue2_gate_queue_cancel_and_original_engine(monkeypatch):
    async def idle():await asyncio.Event().wait()
    monkeypatch.setattr(main,'worker',idle)
    import app.yue2_backend as backend
    def capability(root):
        data=backend.settings(root);return {'installed':True,'enabled':data.get('enabled',False),'ready':data.get('enabled',False),'usage_mode':'noncommercial-research','reason':'test'}
    monkeypatch.setattr(backend,'capability',capability)
    with TestClient(main.app) as c:
        assert c.put('/api/v1/engines/yue2',json={'enabled':True}).status_code==401
        assert c.post('/api/v1/login',json={'password':'test-secret'}).status_code==200
        h={'X-Music-Client':'web'}
        pid=c.post('/api/v1/projects',headers=h,json={'name':'yue2-test'}).json()['id']
        body={'type':'generate_yue2','project_id':pid,'lyrics':'我见过','prompt':'Mandarin singing','abc':score_to_abc(fixture_score())['abc']}
        assert c.post('/api/v1/jobs',headers=h,json=body).status_code==422
        assert c.put('/api/v1/engines/yue2',headers=h,json={'enabled':True}).status_code==200
        r=c.post('/api/v1/jobs',headers={**h,'Idempotency-Key':'yue2-unique'},json=body);assert r.status_code==202,r.text
        assert c.post('/api/v1/jobs',headers={**h,'Idempotency-Key':'yue2-unique'},json=body).json()==r.json()
        stored=c.get('/api/v1/jobs/'+r.json()['id']).json()['input'];assert stored['abc']==body['abc'] and stored['runtime']['model']=='m-a-p/YuE2-3B'
        assert c.put('/api/v1/engines/yue2',headers=h,json={'enabled':False}).status_code==200
        assert c.get('/api/v1/jobs/'+r.json()['id']).json()['state']=='canceled'
        assert c.post('/api/v1/jobs/'+r.json()['id']+'/retry',headers=h).status_code==422
        original=c.post('/api/v1/jobs',headers=h,json={'project_id':pid,'type':'generate_song','lyrics':'我见过'})
        assert original.status_code==202
        assert c.get('/api/v1/jobs/'+original.json()['id']).json()['input']['runtime']['model']=='acestep-v15-turbo'
