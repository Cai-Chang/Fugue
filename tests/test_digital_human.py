import json,time,uuid
from pathlib import Path
import pytest
from app.main import db,ROOT
from app import digital_human
from test_studio_workspace import client,upload

@pytest.mark.parametrize('line',[b'100\n',b'null\n',b'[1,2]\n',b'"loaded"\n',b'non-json log\n'])
def test_model_log_scalars_are_not_progress_events(line):
 assert digital_human.progress_event(line)=={}

def test_structured_tts_event_is_preserved():
 assert digital_human.progress_event(b'{"audio_duration":2.5,"stage":"ready"}')=={'audio_duration':2.5,'stage':'ready'}

@pytest.mark.parametrize('ratio',['auto','16:9','9:16','1:1','4:3','3:4'])
def test_output_geometry_preserves_direction_and_bounds(ratio):
 from app.realita_geometry import output_geometry
 w,h,_=output_geometry(ratio,(537,955))
 assert w%32==h%32==0 and max(w,h)<=1024 and w*h<=550000
 if ratio in ('auto','9:16','3:4'):assert w<h
 if ratio=='auto':assert abs(w/h-537/955)<.04

def test_portrait_submission_keeps_shape(client,monkeypatch):
 monkeypatch.setattr(digital_human,'status',lambda:{'ready':True})
 image=upload(client)
 r=client.post('/api/v1/digital-human/jobs',json={'mode':'ref2va','image_key':image['key'],'speech':'你好','ratio':'9:16'})
 assert r.status_code==202,r.text
 with db() as con:v=json.loads(con.execute('SELECT input FROM video_jobs WHERE id=?',(r.json()['id'],)).fetchone()[0])
 assert (v['width'],v['height'],v['ratio'])==(544,960,'9:16')

def audio(user):
 aid=uuid.uuid4().hex;p=ROOT/(aid+'.wav');p.write_bytes(b'fixture-audio')
 with db() as con:con.execute('INSERT INTO avatar_audio VALUES(?,?,?,?,?,?)',(aid,user,'sample.wav',str(p),10,time.time()))
 return aid

def test_realita_status_and_not_ready(client,monkeypatch):
 monkeypatch.setattr(digital_human,'config_path',lambda:ROOT/'no-config.json')
 assert client.get('/api/v1/digital-human/status').json()['ready'] is False
 assert client.post('/api/v1/digital-human/jobs',json={'image_key':'upload:'+'a'*32,'audio_id':'b'*32}).status_code==503

def test_realita_owned_snapshot_and_busy(client,monkeypatch):
 monkeypatch.setattr(digital_human,'status',lambda:{'ready':True})
 username=client.get('/api/v1/me').json()['username']
 with db() as con:user=con.execute('SELECT id FROM users WHERE username=?',(username,)).fetchone()[0]
 a=audio(user);image=upload(client)
 body={'image_key':image['key'],'audio_id':a,'duration':8,'motion':'轻轻点头'}
 r=client.post('/api/v1/digital-human/jobs',json=body);assert r.status_code==202,r.text
 jid=r.json()['id']
 with db() as con:
  value=json.loads(con.execute('SELECT input FROM video_jobs WHERE id=?',(jid,)).fetchone()[0]);assert value['operation']=='digital_human' and value['duration']==8
 assert (ROOT/'video/jobs'/jid/'portrait.png').is_file()
 assert client.post('/api/v1/digital-human/jobs',json=body).status_code==409
 assert client.post('/api/v1/video/jobs/'+jid+'/cancel').status_code==200

def test_realita_rejects_missing_foreign_audio_and_empty_speech(client,monkeypatch):
 monkeypatch.setattr(digital_human,'status',lambda:{'ready':True});image=upload(client)
 body={'image_key':image['key'],'audio_id':audio('other-account')}
 assert client.post('/api/v1/digital-human/jobs',json=body).status_code==404
 assert client.post('/api/v1/digital-human/jobs',json=body|{'mode':'refa2av','speech':' '}).status_code==422


@pytest.mark.parametrize("seconds",[1,5,7,10,60,120])
def test_realita_native_frame_alignment(seconds):
 from app.realita_bridge import aligned_frames
 n=aligned_frames(seconds)
 assert n%17==5 and seconds*24<=n<seconds*24+17

@pytest.mark.parametrize('mode',['tts','ref2va'])
def test_no_audio_modes_accept_text_and_snapshot_without_audio(client,monkeypatch,mode):
 monkeypatch.setattr(digital_human,'status',lambda:{'ready':True})
 image=upload(client);body={'mode':mode,'image_key':image['key'],'speech':'你好，我是赋格的数字人助手。','voice':'zh-huayan'}
 r=client.post('/api/v1/digital-human/jobs',json=body);assert r.status_code==202,r.text
 jid=r.json()['id'];folder=ROOT/'video/jobs'/jid
 assert (folder/'portrait.png').exists() and not (folder/'audio.wav').exists()
 with db() as con:
  value=json.loads(con.execute('SELECT input FROM video_jobs WHERE id=?',(jid,)).fetchone()[0])
  assert value['mode']==mode and value['audio_id'] is None and value['scene_prompt'] and value['speech']==body['speech']

@pytest.mark.parametrize('mode',['tts','ref2va','refa2av'])
def test_text_modes_require_speech(client,monkeypatch,mode):
 monkeypatch.setattr(digital_human,'status',lambda:{'ready':True});image=upload(client)
 r=client.post('/api/v1/digital-human/jobs',json={'mode':mode,'image_key':image['key'],'audio_id':'a'*32 if mode=='refa2av' else None,'speech':' '})
 assert r.status_code==422


def test_per_mode_readiness_blocks_native_only(client,monkeypatch):
 monkeypatch.setattr(digital_human,'status',lambda:{'ready':True,'capabilities':[{'mode':'ref2va','ready':False,'reason':'原生模式尚未验收'}]})
 r=client.post('/api/v1/digital-human/jobs',json={'mode':'ref2va','image_key':'upload:'+'a'*32,'speech':'你好'})
 assert r.status_code==503 and '尚未验收' in r.text


def test_native_ref2va_has_only_image_conditioning():
 from app.realita_lightx_entry import encode_image_only
 from types import SimpleNamespace
 seen=[]
 runner=SimpleNamespace(generate_audio=True,request_num_frames=124,input_info=SimpleNamespace(audio_path='',image_path=['portrait.png'],prompt='person',motions=[]),clear_conditioning_state=lambda:None,_resolve_request_geometry=lambda:None)
 runner._prepare_references=lambda sources:(seen.append(sources) or [SimpleNamespace(kind='image')])
 runner.text_encoders=[SimpleNamespace(infer=lambda *a,**kw:{'tokens':True})]
 runner._encode_references=lambda refs:('video-latents',[])
 result=encode_image_only(runner,lambda *a,**kw:{0:'speaks'})
 assert seen==[{'image':['portrait.png']}] and runner.condition_audio_latents==[] and result['text_encoder_output']
 runner.input_info.audio_path='not-allowed.wav'
 with pytest.raises(RuntimeError,match='must not receive'):encode_image_only(runner,lambda *a,**kw:{0:'speaks'})
