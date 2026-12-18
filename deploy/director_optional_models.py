"""Download pinned optional Director weights; never touch the original H3 environment."""
import hashlib,json,os,shutil,time
from pathlib import Path
os.environ.update(HF_ENDPOINT='https://hf-mirror.com',HF_HOME='/data/bld/director/cache/huggingface',HF_HUB_DISABLE_XET='1',HF_HUB_DOWNLOAD_TIMEOUT='120')
import requests
from huggingface_hub import hf_hub_download
root=Path('/data/bld/director/models')
files=[('speach1sdef178/MiniMax-H3-Semantic-Bridge','MiniMaxH3_SemanticBridge_v1.safetensors','semantic_bridge'),('Comfy-Org/RelayVSR','diffusion_models/relayvsr_x2_lightx2v_int8_convrot.safetensors','diffusion_models'),('Comfy-Org/RelayVSR','vae/relayvsr_flash_vae_x2_fp32.safetensors','vae')]
manifest=[]
for repo,name,folder in files:
    metadata=requests.get('https://hf-mirror.com/api/models/'+repo,timeout=30);metadata.raise_for_status();revision=metadata.json()['sha'];dest=root/folder/Path(name).name;dest.parent.mkdir(parents=True,exist_ok=True)
    print('DOWNLOAD',repo,name,revision,flush=True)
    for attempt in range(6):
        try:
            source=hf_hub_download(repo,name,revision=revision);shutil.copyfile(source,dest);break
        except Exception as exc:
            print('RETRY',attempt,type(exc).__name__,flush=True)
            if attempt==5:raise
            time.sleep(10)
    digest=hashlib.sha256()
    with dest.open('rb') as stream:
        for block in iter(lambda:stream.read(4*1024*1024),b''):digest.update(block)
    manifest.append({'repo':repo,'revision':revision,'file':name,'size':dest.stat().st_size,'sha256':digest.hexdigest()});print('DOWNLOADED',dest.name,dest.stat().st_size,flush=True)
    (root/'manifest.json').write_text(json.dumps(manifest,indent=2))
cfg=Path('/data/bld/director/config.json');value=json.loads(cfg.read_text());value['resources']={'relay_model':'relayvsr_x2_lightx2v_int8_convrot.safetensors','relay_vae':'relayvsr_flash_vae_x2_fp32.safetensors'};cfg.write_text(json.dumps(value));print('WEIGHTS_READY; restart CPU tools to refresh schema',flush=True)
