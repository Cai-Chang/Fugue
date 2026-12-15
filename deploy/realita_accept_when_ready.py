"""Bounded post-download smoke tests; no readiness marker on failed inference."""
import json,os,shutil,subprocess,time
from pathlib import Path
root=Path('/data/bld/digital-human');cfg=json.loads((root/'config.json').read_text());app=Path('/data/bld/ai-music')
deadline=time.time()+24*3600
required=[Path(cfg[k]) for k in ('fp8_dit','fp8_text','fp8_vae')]+[Path(cfg['model'])/'text_encoder/model-00014-of-00014.safetensors',Path(cfg['model'])/'audio_vae/diffusion_pytorch_model.safetensors']
while not all(p.is_file() and p.stat().st_size>100 for p in required):
    if time.time()>deadline:raise RuntimeError('Model download did not complete within acceptance wait window')
    time.sleep(30)
print('MODEL_FILES_READY',flush=True)
import sqlite3
while True:
    with sqlite3.connect(app/'data/music.db') as con:busy=con.execute("SELECT COUNT(*) FROM video_jobs WHERE state IN ('queued','running')").fetchone()[0]
    if not busy:break
    if time.time()>deadline:raise RuntimeError('GPU queue remained busy')
    time.sleep(15)
results=[]
for mode in ('refa2v','refa2av'):
    folder=root/'acceptance'/mode;folder.mkdir(parents=True,exist_ok=True)
    source=Path(cfg['source'])/'assets/inputs/audio'
    shutil.copyfile(source/'seko_input.png',folder/'portrait.png')
    subprocess.run(['ffmpeg','-nostdin','-v','error','-y','-i',str(source/'seko_input.mp3'),'-t','6','-ac','1','-ar','24000',str(folder/'audio.wav')],check=True)
    value={'mode':mode,'prompt':'A person speaks calmly to the camera. Keep the same face, clothing and background.','speech':'你好，我是赋格的数字人助手。很高兴见到你。','motion':'The person speaks naturally with subtle head movements.','duration':5,'seed':42}
    request=folder/'request.json';request.write_text(json.dumps(value));started=time.time()
    with (folder/'inference.log').open('w') as log:
        p=subprocess.Popen([cfg['python'],str(app/'app/realita_bridge.py'),str(request),str(root/'config.json')],stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        try:code=p.wait(timeout=7200)
        except subprocess.TimeoutExpired:
            import signal
            os.killpg(p.pid,signal.SIGKILL);p.wait();raise RuntimeError(mode+' smoke test timed out')
    if code:raise RuntimeError(mode+' failed; inspect '+str(folder/'inference.log'))
    data=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(folder/'video.mp4')]))
    assert any(s['codec_type']=='video' for s in data['streams']) and any(s['codec_type']=='audio' for s in data['streams'])
    assert float(data['format']['duration'])>=4
    results.append({'mode':mode,'seconds_elapsed':round(time.time()-started,2),'media_duration':data['format']['duration'],'path':str(folder/'video.mp4')})
    print('SMOKE_PASS',mode,flush=True)
(root/'acceptance/report.json').write_text(json.dumps({'technical_smoke_passed':True,'realtime_accepted':False,'naturalness_requires_review':True,'results':results},indent=2))
Path(cfg['validated_marker']).write_text('Both offline modes produced playable video and audio. Live/interactive use remains unaccepted.\n')
print('OFFLINE_READY_ENABLED; visual and listening review still required',flush=True)
