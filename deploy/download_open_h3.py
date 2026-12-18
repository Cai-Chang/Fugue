"""Resumable, hash-verified release downloads; all weights stay under /data."""
import concurrent.futures,hashlib,json,os,time
from pathlib import Path
import requests
root=Path('/data/bld/open-h3-regenerate');manifest=json.loads((root/'model-manifest.json').read_text())
def download(item):
    name=item['rfilename'];dest=root/'models'/('loras' if name.startswith('lora/') else 'vae')/Path(name).name;dest.parent.mkdir(parents=True,exist_ok=True)
    size=item['size'];partial=dest.with_suffix('.partial');state=dest.with_suffix('.ranges.json');step=16*1024*1024
    if dest.exists():
        if dest.stat().st_size==size and hashlib.file_digest(dest.open('rb'),'sha256').hexdigest()==item['lfs']['sha256']:return
        raise RuntimeError('Existing weight checksum mismatch: '+name)
    done=set(json.loads(state.read_text())) if state.exists() else set();fd=os.open(partial,os.O_CREAT|os.O_RDWR,0o600)
    def chunk(start):
        end=min(size,start+step)-1
        for attempt in range(20):
            try:
                host='https://hf-mirror.com' if attempt%3!=2 else 'https://huggingface.co'
                url=f"{host}/{manifest['repo']}/resolve/{manifest['revision']}/{name}?download=true&r={start}&attempt={attempt}"
                r=requests.get(url,headers={'Range':f'bytes={start}-{end}'},timeout=(25,120),stream=True);r.raise_for_status()
                if r.status_code!=206 or not r.headers.get('Content-Range','').startswith(f'bytes {start}-'):r.close();raise RuntimeError('Range ignored')
                if r.status_code!=206 or len(r.content)!=end-start+1:raise RuntimeError('Unexpected range response')
                os.pwrite(fd,r.content,start);return start
            except Exception as exc:
                print('RETRY',name,start,type(exc).__name__,flush=True);time.sleep(min(15,attempt+1))
        raise RuntimeError('Range download exhausted: '+name)
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=20) as pool:
            pending=[n for n in range(0,size,step) if n not in done]
            for future in concurrent.futures.as_completed([pool.submit(chunk,n) for n in pending]):
                start=future.result()
                done.add(start);state.write_text(json.dumps(sorted(done)))
                if len(done)%8==0:print('PROGRESS',name,round(sum(min(step,size-n) for n in done)/size*100,1),flush=True)
    finally:os.close(fd)
    with partial.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
    if partial.stat().st_size!=size or digest!=item['lfs']['sha256']:raise RuntimeError('Downloaded model checksum mismatch')
    partial.replace(dest);print('VERIFIED',name,digest,flush=True)
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:list(pool.map(download,manifest['files']))
(root/'MODELS_VERIFIED').write_text(manifest['revision']);print('ALL_MODELS_VERIFIED',flush=True)
