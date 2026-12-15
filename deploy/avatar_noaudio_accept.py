"""After original Realita smoke tests pass, test both no-upload-audio paths."""
import json,subprocess,time,shutil,sqlite3,os,signal
from pathlib import Path
root=Path('/data/bld/digital-human');app=Path('/data/bld/ai-music');cfg=json.loads((root/'config.json').read_text());deadline=time.time()+24*3600
while not Path(cfg['validated_marker']).is_file() or not Path(cfg['tts_validated_marker']).is_file():
    if time.time()>deadline:raise RuntimeError('Base model or local TTS not ready within acceptance window')
    time.sleep(30)
results=[]
modes=os.environ.get('FUGUE_AVATAR_ACCEPT_MODES','tts,ref2va').split(',')
if not modes or any(mode not in ('tts','ref2va') for mode in modes):raise ValueError('Invalid acceptance modes')
for mode in modes:
    while True:
        with sqlite3.connect(app/'data/music.db') as con:busy=con.execute("SELECT COUNT(*) FROM video_jobs WHERE state IN ('queued','running')").fetchone()[0]
        if not busy:break
        if time.time()>deadline:raise RuntimeError('Platform queue remained busy')
        time.sleep(15)
    folder=root/'acceptance'/(mode+'-'+time.strftime('%Y%m%d-%H%M%S'));folder.mkdir(parents=True,exist_ok=False)
    shutil.copyfile(Path(cfg['source'])/'assets/inputs/audio/seko_input.png',folder/'portrait.png')
    assert not (folder/'audio.wav').exists(),'Use a fresh acceptance folder'
    data={'mode':mode,'duration':5,'seed':42,'scene_prompt':'A person speaks naturally to the camera, fixed portrait composition.','speech':'你好，我是赋格的数字人助手。','motion':'The person speaks calmly and smiles gently.','voice':'zh-huayan','rate':1,'voice_description':'温暖清晰的普通话女声。'}
    request=folder/'request.json';request.write_text(json.dumps(data));started=time.time()
    with (folder/'inference.log').open('w') as log:
        p=subprocess.Popen([cfg['python'],str(app/'app/realita_bridge.py'),str(request),str(root/'config.json')],stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        try:code=p.wait(timeout=7200)
        except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);p.wait();raise RuntimeError(mode+' timed out')
    if code:raise RuntimeError(mode+' failed; inspect '+str(folder/'inference.log'))
    meta=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(folder/'video.mp4')]))
    assert {'audio','video'}<={s['codec_type'] for s in meta['streams']}
    if mode=='ref2va':assert not (folder/'audio.wav').exists(),'Ref2VA unexpectedly received generated/reference audio'
    results.append({'mode':mode,'elapsed':time.time()-started,'duration':meta['format']['duration'],'audio_wav_exists':(folder/'audio.wav').exists(),'path':str(folder/'video.mp4')})
    print('NOAUDIO_SMOKE_PASS',mode,flush=True)
(root/'acceptance/noaudio-report.json').write_text(json.dumps({'technical_smoke_passed':True,'realtime_accepted':False,'results':results},indent=2))
if 'ref2va' in modes:Path(cfg['native_validated_marker']).write_text('Ref2VA image-only conditioning produced playable joint audio-video; listening review still needed.\n')
