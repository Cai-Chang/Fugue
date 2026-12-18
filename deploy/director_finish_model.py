"""Repair incomplete sparse ranges, verify SHA-256, then enable the optional model."""
import concurrent.futures,hashlib,json,os,shutil,time,uuid
from pathlib import Path
import requests
root=Path('/data/bld/director');revision='202c35eb0a5bb64b7017d5a09ea9acea87b7a081';repo='Comfy-Org/RelayVSR';name='diffusion_models/relayvsr_x2_lightx2v_int8_convrot.safetensors';size=5163295248
stage=root/'models/diffusion_models/relayvsr_x2_lightx2v_int8_convrot.range-part';partial=next((root/'cache/huggingface/hub/models--Comfy-Org--RelayVSR/blobs').glob('*.incomplete'));expected=partial.name.split('.')[0]
if not stage.exists():stage=stage.with_suffix('.safetensors')
fd=os.open(stage,os.O_RDWR);ranges=[];pos=0
while pos<size:
    try:begin=os.lseek(fd,pos,os.SEEK_HOLE)
    except OSError:break
    if begin>=size:break
    try:end=os.lseek(fd,begin,os.SEEK_DATA)
    except OSError:end=size
    start=max(0,begin-1024*1024);stop=min(size,end+1024*1024)
    ranges.extend((i,min(i+4*1024*1024,stop)-1) for i in range(start,stop,4*1024*1024));pos=end
print('REPAIR_RANGES',ranges,flush=True)
url='https://hf-mirror.com/'+repo+'/resolve/'+revision+'/'+name
def repair(pair):
    offset,end=pair
    for attempt in range(15):
        try:
            with requests.get(url+'?download=true&repair='+uuid.uuid4().hex,headers={'Range':f'bytes={offset}-{end}','Accept-Encoding':'identity'},stream=True,timeout=(20,40)) as r:
                if r.status_code!=206 or r.headers.get('Content-Range')!=f'bytes {offset}-{end}/{size}':raise RuntimeError('Invalid repair range HTTP '+str(r.status_code))
                for data in r.iter_content(256*1024):
                    if offset+len(data)>end+1:raise RuntimeError('Overlong repair response')
                    os.pwrite(fd,data,offset);offset+=len(data)
                if offset!=end+1:raise RuntimeError('Short repair response')
            print('REPAIRED',pair,flush=True);return
        except Exception as exc:
            print('RETRY_REPAIR',offset,type(exc).__name__,flush=True)
            if attempt==14:raise
            time.sleep(2)
try:
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:list(pool.map(repair,ranges))
finally:os.close(fd)
digest=hashlib.sha256()
with stage.open('rb') as stream:
    for block in iter(lambda:stream.read(4*1024*1024),b''):digest.update(block)
if digest.hexdigest()!=expected:raise RuntimeError('Model checksum mismatch; not activated')
dest=stage.with_suffix('.safetensors');stage.replace(dest);print('RELAY_VERIFIED',expected,flush=True)
os.environ.update(HF_ENDPOINT='https://hf-mirror.com',HF_HOME=str(root/'cache/huggingface'),HF_HUB_DISABLE_XET='1')
from huggingface_hub import hf_hub_download
vae='vae/relayvsr_flash_vae_x2_fp32.safetensors';source=hf_hub_download(repo,vae,revision=revision);shutil.copyfile(source,root/'models/vae'/Path(vae).name)
cfg=root/'config.json';value=json.loads(cfg.read_text());value['resources']={'relay_model':dest.name,'relay_vae':Path(vae).name};tmp=cfg.with_suffix('.ready.tmp');tmp.write_text(json.dumps(value));tmp.chmod(0o600);tmp.replace(cfg)
(root/'models/relay-manifest.json').write_text(json.dumps({'repo':repo,'revision':revision,'sha256':expected,'file':dest.name,'bytes':size},indent=2));print('RELAY_WEIGHTS_READY',flush=True)
