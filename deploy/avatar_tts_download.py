"""Download only the selected local speech voices under /data."""
import os,json,time
from pathlib import Path
root=Path('/data/bld/digital-human');os.environ.update(HF_ENDPOINT='https://hf-mirror.com',HF_HOME=str(root/'cache/huggingface'),HF_HUB_DISABLE_XET='1',HF_HUB_DOWNLOAD_TIMEOUT='90')
from huggingface_hub import hf_hub_download
voices={'zh-huayan':'zh/zh_CN/huayan/medium/zh_CN-huayan-medium','en-lessac':'en/en_US/lessac/medium/en_US-lessac-medium'}
for name,base in voices.items():
    for suffix in ('.onnx','.onnx.json'):
        for attempt in range(10):
            try:
                print('VOICE_DOWNLOAD',name,suffix,flush=True)
                hf_hub_download('rhasspy/piper-voices',base+suffix,local_dir=str(root/'tts/models'));break
            except Exception as e:print('RETRY',type(e).__name__,str(e)[:200],flush=True);time.sleep(30)
        else:raise RuntimeError('Voice download failed: '+name)
    try:hf_hub_download('rhasspy/piper-voices',base.rsplit('/',1)[0]+'/MODEL_CARD',local_dir=str(root/'tts/models'))
    except Exception:pass
print('TTS_VOICES_DOWNLOADED',flush=True)
