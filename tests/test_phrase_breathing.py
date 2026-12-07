from copy import deepcopy
import pytest
from app.document_calibration import parse_document
from app.phrase_breathing import add_phrase_breaths
from app.yue2_score import score_to_abc,notation


def test_line_rests_keep_words_pitch_bars_and_source_immutable():
    s=parse_document('测试\n主歌\n(C) (G)\n1 2 3 4 | 5 6 5 3 |\n你我同行 | 一起唱歌 |\n副歌\n(C)\n5 4 3 2 |\n抬头看天 |')
    s['lyrics']='[Verse]\n你我同行\n一起唱歌\n[Chorus]\n抬头看天';s['bpm']=152
    before=deepcopy(s);r=add_phrase_breaths(s)
    assert s==before and r['source_notes']==s['source_notes']
    assert r['duration_tick']==s['duration_tick']
    assert [(n['midi_pitch'],n['lyric']) for n in r['notes']]==[(n['midi_pitch'],n['lyric']) for n in s['notes']]
    assert [x['rest_tick'] for x in r['phrase_breathing']['lines']]==[240,480,240]
    parsed=notation().parse_abc(score_to_abc(r)['abc']).voices['Vocal']
    assert len(parsed.notes)==len(s['notes'])
    assert all(n['start_tick']//1920==o['start_tick']//1920 for n,o in zip(r['notes'],s['notes']))
    with pytest.raises(ValueError,match='已安排'):add_phrase_breaths(r)


def test_dense_line_is_reported_without_deleting_notes_or_repeated_compression():
    s=parse_document('测试\n主歌\n(C)\n1 2 3 4 |\n'+'你'*32+' |')
    # A note-dense score is allowed to yield less than the requested rest.
    r=add_phrase_breaths(s)
    assert len(r['notes'])==len(s['notes'])
    assert all(n['duration_tick']>=60 for n in r['notes'])
    assert r['phrase_breathing']['lines'][0]['status']=='limited_by_note_density'


def test_mismatched_lyrics_rejected_and_existing_rest_not_removed():
    s=parse_document('测试\n主歌\n(C) (G)\n1 2 3 0 | 4 5 6 0 |\n你我走 | 一起唱 |')
    s['lyrics']='[Verse]\n你我走\n一起唱'
    r=add_phrase_breaths(s)
    assert r['notes']==s['notes']
    s['lyrics']='错误歌词'
    with pytest.raises(ValueError,match='不一致'):add_phrase_breaths(s)


def test_wordless_tail_is_a_vocal_rest_in_native_abc_not_an_extra_sung_note():
    s=parse_document('测试\n主歌\n(C)\n1 2 3 4 |\n你我同行 |\n(G)\n5 — — — |')
    r=add_phrase_breaths(s)
    assert len(r['notes'])==len(s['notes']) and r['source_notes']==s['source_notes']
    assert r['notes'][-1]['vocal_rest']
    parsed=notation().parse_abc(score_to_abc(r)['abc']).voices['Vocal']
    assert len(parsed.notes)==4 and r['phrase_breathing']['lines'][0]['rest_tick']==1920
    import io,mido
    from app.score import midi_bytes
    midi=mido.MidiFile(file=io.BytesIO(midi_bytes(r)))
    assert len([m for m in midi.tracks[0] if m.type=='note_on'])==4
    assert sum(m.time for m in midi.tracks[0])==3840


def test_breathing_endpoint_saves_draft_and_report_without_changing_old_version(monkeypatch):
    import asyncio
    from fastapi.testclient import TestClient
    from app import main
    async def idle():await asyncio.Event().wait()
    monkeypatch.setattr(main,'worker',idle)
    s=parse_document('测试\n主歌\n(C)\n1 2 3 4 |\n你我同行 |')
    with TestClient(main.app) as c:
        c.post('/api/v1/login',json={'password':'test-secret'}).raise_for_status();h={'X-Music-Client':'web'}
        pid=c.post('/api/v1/projects',headers=h,json={'name':'breathing-api'}).json()['id']
        c.post(f'/api/v1/projects/{pid}/score-versions',headers=h,json={'content':s}).raise_for_status()
        r=c.post(f'/api/v1/projects/{pid}/phrase-breathing',headers=h,json={'content':s});r.raise_for_status()
        versions=c.get('/api/v1/projects/'+pid).json()['versions']
        assert len(versions)==2 and all(not v['confirmed'] for v in versions)
        assert next(v['content'] for v in versions if v['id']!=r.json()['version_id'])==s
        report=c.get('/api/v1/assets/'+r.json()['report_asset_id']+'/download');report.raise_for_status()
        assert report.json()['lines'][0]['rest_tick']==240
        assert c.post(f'/api/v1/projects/{pid}/phrase-breathing',headers=h,json={'content':r.json()['score']}).status_code==422
