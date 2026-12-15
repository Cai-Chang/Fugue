"""Resumable model preparation. Run on server; every large file stays under /data."""
import os,time,json
from pathlib import Path
root=Path('/data/bld/digital-human')
os.environ.update(HF_ENDPOINT='https://hf-mirror.com',HF_HOME=str(root/'cache/huggingface'),HF_HUB_DISABLE_XET='1',HF_HUB_DOWNLOAD_TIMEOUT='120',HF_HUB_ETAG_TIMEOUT='30')
from huggingface_hub import snapshot_download,hf_hub_download
for repo,name in [('sensenova/SenseNova-Realita-V1.0','SenseNova-Realita-V1.0'),('lightx2v/SenseNova-Realita-V1.0-FP8','SenseNova-Realita-V1.0-FP8')]:
    for attempt in range(20):
        try:
            print('DOWNLOAD',repo,flush=True)
            snapshot_download(repo,local_dir=str(root/'models'/name),max_workers=4,ignore_patterns=['text_encoder/model-*.safetensors','transformer_realita/*.safetensors','vae/*.safetensors'] if name=='SenseNova-Realita-V1.0' else None)
            if name=='SenseNova-Realita-V1.0':
                index=json.loads((root/'models'/name/'text_encoder/model.safetensors.index.json').read_text())['weight_map']
                shards={v for k,v in index.items() if k.startswith('model.visual.') or k.startswith('visual.')}
                if not shards:raise RuntimeError('No vision shards found in official index')
                print('VISION_SHARDS',sorted(shards),flush=True)
                for shard in shards:hf_hub_download(repo,'text_encoder/'+shard,local_dir=str(root/'models'/name))
            print('COMPLETE',repo,flush=True);break
        except Exception as e:
            print('RETRY',attempt,type(e).__name__,str(e)[:400],flush=True);time.sleep(15)
    else:raise RuntimeError('Model download did not finish: '+repo)
(root/'models/READY').write_text('Downloaded; inference acceptance still required.\n')
