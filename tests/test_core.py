import os
import tempfile
from fastapi.testclient import TestClient
from app.main import app
from app.score import parse_text,validate_score,midi_bytes

def test_score_import():
    score=parse_text('测试\nBPM：72\n副歌\n(F) (G)\n5 5 5 4 | 3 2 3 — |\n我 见 过 你 在 | 32.1 |')
    assert len(score['notes'])==7
    assert score['notes'][-1]['duration_tick']==960
    assert len(score['issues'])==2
    assert midi_bytes(score)[:4]==b'MThd'

def test_auth_versions_jobs():
    with TestClient(app) as client:
        assert client.get('/api/v1/projects').status_code==401
        assert client.post('/api/v1/login',json={'password':'wrong'}).status_code==401
        assert client.post('/api/v1/login',json={'password':'test-secret'}).status_code==200
        headers={'X-Music-Client':'web'}
        project=client.post('/api/v1/projects',json={'name':'test'},headers=headers).json()
        score=parse_text('测试\n副歌\n1 2 3 4 |\n你 好 世 界 |')
        version=client.post('/api/v1/projects/'+project['id']+'/score-versions',json={'content':score,'confirm':True},headers=headers)
        assert version.status_code==200,version.text
        payload={'project_id':project['id'],'type':'preview','score_version_id':version.json()['id']}
        headers['Idempotency-Key']='same-request'
        first=client.post('/api/v1/jobs',json=payload,headers=headers)
        assert first.status_code==202
        assert client.post('/api/v1/jobs',json=payload,headers=headers).json()==first.json()
        payload['seed']=43
        assert client.post('/api/v1/jobs',json=payload,headers=headers).status_code==409
        assert client.post('/api/v1/projects',json={'name':'forbidden'},headers={'Origin':'https://other.test','X-Music-Client':'web'}).status_code==403
        assert client.get('/api/v1/versions/'+version.json()['id']+'/midi').status_code==200

def test_overlap_rejected():
    score=parse_text('测试\n副歌\n1 2 3 4 |\n你 好 世 界 |')
    score['notes'][1]['start_tick']=0
    import pytest
    with pytest.raises(ValueError):validate_score(score)
