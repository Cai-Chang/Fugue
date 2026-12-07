from copy import deepcopy
from pathlib import Path
from app.document_calibration import parse_document,normalize_lyrics
from app.score import extract_docx
from app.yue2_score import score_to_abc
import io,zipfile
from fastapi.testclient import TestClient
from app import main

def test_uneven_word_split_preserves_pitch_and_total_time_on_native_grid():
    s=parse_document('测试\n主歌\n(C)\n1 2 3 4 |\n你我走过那漫长的夜 |')
    for source in s['source_notes']:
        parts=[n for n in s['notes'] if n['source_id']==source['source_id']]
        assert parts[0]['start_tick']==source['start_tick']
        assert sum(n['duration_tick'] for n in parts)==source['duration_tick']
        assert all(n['midi_pitch']==source['midi_pitch'] and n['duration_tick']%60==0 for n in parts)
    assert ''.join(n['lyric'] for n in s['notes'] if n['lyric'] not in ('+','SP'))=='你我走过那漫长的夜'
    score_to_abc(s)

def test_prechorus_is_not_mislabeled_as_chorus():
    s=parse_document('测试\n预副歌\n(C)\n1 2 3 4 |\n你我同行 |\n副歌\n(C)\n5 4 3 2 |\n抬头唱歌 |')
    abc=score_to_abc(s)['abc'];assert '% pre-chorus\n' in abc and '% chorus\n' in abc

def test_register_shift_cannot_mutate_source_or_double_shift_wordless_notes():
    s=parse_document('测试\n主歌\n(C)\n1 2 3 4 |\n你我同行 |\n(C)\n1 — — — |')
    original=deepcopy(s['source_notes'])
    for note in s['notes']:note['midi_pitch']-=12
    assert s['source_notes']==original

def test_actual_document_keeps_all_words_and_every_source_note():
    import os,pytest
    fixture=os.environ.get('FUGUE_PRIVATE_SCORE_FIXTURE')
    if not fixture:pytest.skip('Private Word acceptance fixture is intentionally excluded from the source release')
    text=extract_docx(Path(fixture).read_bytes())
    s=parse_document(text);assert len(normalize_lyrics(s['lyrics']))==548 and not s['issues']
    assert s['duration_tick']==124*1920
    for original in s['source_notes']:
        rendered=[n for n in s['notes'] if n['source_id']==original['source_id']]
        assert sum(n['duration_tick'] for n in rendered)==original['duration_tick']
        assert all(n['midi_pitch']==original['midi_pitch'] and n['duration_tick']%60==0 for n in rendered)
    s['bpm']=152;score_to_abc(s)

def test_calibration_saves_new_versions_preserves_source_and_checks_lyrics(monkeypatch):
    import asyncio
    async def idle():await asyncio.Event().wait()
    monkeypatch.setattr(main,'worker',idle)
    xml='<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'+''.join('<w:p><w:r><w:t>'+s+'</w:t></w:r></w:p>' for s in ['测试','主歌','(C)','1 2 3 4 |','你我都见过 |'])+'</w:body></w:document>'
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w') as z:z.writestr('word/document.xml',xml)
    content=stream.getvalue()
    with TestClient(main.app) as c:
        c.post('/api/v1/login',json={'password':'test-secret'}).raise_for_status();h={'X-Music-Client':'web'}
        pid=c.post('/api/v1/projects',headers=h,json={'name':'calibration-api'}).json()['id']
        uploaded=c.post(f'/api/v1/projects/{pid}/imports',headers=h,files={'file':('test.docx',content,'application/vnd.openxmlformats-officedocument.wordprocessingml.document')});uploaded.raise_for_status();aid=uploaded.json()['asset_id']
        body={'source_asset_id':aid,'basis':'C4','bpm':152,'lyrics':'[Verse]\n你我都见过'}
        first=c.post(f'/api/v1/projects/{pid}/yue2-calibrations',headers=h,json=body);assert first.status_code==200,first.text
        second=c.post(f'/api/v1/projects/{pid}/yue2-calibrations',headers=h,json={**body,'basis':'C3'});assert second.status_code==200,second.text
        assert first.json()['report']['syllables']==5 and first.json()['report']['source_note_count']==4
        assert all(a['midi_pitch']-b['midi_pitch']==12 for a,b in zip(first.json()['score']['notes'],second.json()['score']['notes']))
        assert len(c.get(f'/api/v1/projects/{pid}').json()['versions'])==3
        assert c.get('/api/v1/assets/'+aid+'/download').content==content
        assert c.post(f'/api/v1/projects/{pid}/yue2-calibrations',headers=h,json={**body,'lyrics':'你我走过'}).status_code==422
