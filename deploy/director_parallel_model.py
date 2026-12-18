"""Resume the optional RelayVSR download with checked HTTP byte ranges."""
import concurrent.futures,hashlib,json,os,re,shutil,time
from pathlib import Path
import requests
root=Path('/data/bld/director');revision='202c35eb0a5bb64b7017d5a09ea9acea87b7a081';repo='Comfy-Org/RelayVSR';name='diffusion_models/relayvsr_x2_lightx2v_int8_convrot.safetensors';size=5163295248
partial=next((root/'cache/huggingface/hub/models--Comfy-Org--RelayVSR/blobs').glob('*.incomplete'))
expected=partial.name.split('.')[0]
if not re.fullmatch(r'[a-f0-9]{64}',expected):raise RuntimeError('Missing model SHA-256')
dest=root/'models/diffusion_models'/Path(name).name;stage=dest.with_suffix('.range-part');start=partial.stat().st_size
if not stage.exists():shutil.copyfile(partial,stage)
fd=os.open(stage,os.O_RDWR);os.ftruncate(fd,size);url='https://hf-mirror.com/'+repo+'/resolve/'+revision+'/'+name;chunk=32*1024*1024
def download(begin):
    end=min(size,begin+chunk)-1
    for attempt in range(10):
        try:
            with requests.get(url+'?download=true&fugue_range='+str(begin),headers={'Range':f'bytes={begin}-{end}','Accept-Encoding':'identity'},stream=True,timeout=(25,90)) as response:
                if response.status_code!=206 or response.headers.get('Content-Range')!=f'bytes {begin}-{end}/{size}':raise RuntimeError('Invalid HTTP range response '+str(response.status_code)+' '+str(response.headers.get('Content-Range')))
                offset=begin
                for data in response.iter_content(1024*1024):
                    if offset+len(data)>end+1:raise RuntimeError('Overlong range')
                    os.pwrite(fd,data,offset);offset+=len(data)
                if offset!=end+1:raise RuntimeError('Incomplete range')
            return end-begin+1
        except Exception:
            if attempt==9:raise
            time.sleep(3+attempt)
done=start;print('RESUME_PREFIX',start,'OF',size,flush=True)
try:
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        for count in pool.map(download,range(start,size,chunk)):
            done+=count;print('RANGE_PROGRESS',done,size,flush=True)
finally:os.close(fd)
digest=hashlib.sha256()
with stage.open('rb') as stream:
    for block in iter(lambda:stream.read(4*1024*1024),b''):digest.update(block)
if digest.hexdigest()!=expected:raise RuntimeError('Model SHA-256 mismatch; not activated')
stage.replace(dest);print('RELAY_MODEL_VERIFIED',expected,flush=True)
os.environ.update(HF_ENDPOINT='https://hf-mirror.com',HF_HOME=str(root/'cache/huggingface'),HF_HUB_DISABLE_XET='1')
from huggingface_hub import hf_hub_download
vae='vae/relayvsr_flash_vae_x2_fp32.safetensors';p=hf_hub_download(repo,vae,revision=revision);shutil.copyfile(p,root/'models/vae'/Path(vae).name)
cfg=root/'config.json';value=json.loads(cfg.read_text());value['resources']={'relay_model':dest.name,'relay_vae':Path(vae).name};cfg.write_text(json.dumps(value));print('RELAY_WEIGHTS_READY',flush=True)
