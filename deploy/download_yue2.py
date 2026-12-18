"""Fetch pinned official source and weights; retain SHA256-verified local files."""
import hashlib,json,os,sys,time,urllib.request,zipfile
from pathlib import Path
root=Path(__file__).resolve().parents[1];models=root/'models/yue2';models.mkdir(parents=True,exist_ok=True)
headers={'User-Agent':'BLD-Music-Research/0.2'}
def get_json(url):
    for retry in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(url,headers=headers),timeout=90) as r:return json.load(r)
        except Exception:
            if retry==4:raise
            time.sleep(2)
def fetch(url,path,expected=None,size=None):
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists() and (size is None or path.stat().st_size==size):
        with path.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
        if not expected or digest==expected:return
    partial=path.with_name(path.name+'.partial')
    for retry in range(6):
        try:
            offset=partial.stat().st_size if partial.exists() else 0
            request=urllib.request.Request(url,headers={**headers,**({'Range':f'bytes={offset}-'} if offset else {})})
            with urllib.request.urlopen(request,timeout=120) as response:
                append=offset and response.status==206
                with partial.open('ab' if append else 'wb') as f:
                    while True:
                        block=response.read(8*1024*1024)
                        if not block:break
                        f.write(block)
            if size is not None and partial.stat().st_size!=size:raise RuntimeError('Incomplete download '+path.name)
            with partial.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
            if expected and digest!=expected:raise RuntimeError('Checksum mismatch '+path.name)
            os.replace(partial,path);print('VERIFIED_DOWNLOAD',str(path.relative_to(root)),path.stat().st_size,digest,flush=True);return
        except Exception as e:
            print('RETRY',path.name,retry+1,type(e).__name__,str(e)[:140],flush=True)
            if retry==5:raise
            time.sleep(2)
def main():
    pinned=models/'download-manifest.json'
    if pinned.exists():manifest=json.loads(pinned.read_text())
    else:
        commit=get_json('https://api.github.com/repos/multimodal-art-projection/YuE/commits/main')['sha']
        manifest={'source_commit':commit,'purpose':'user confirmed non-commercial research testing','models':[]}
        for repo in ['m-a-p/YuE2-3B','m-a-p/YuE2-Vae']:
            info=get_json('https://huggingface.co/api/models/'+repo+'?blobs=true')
            files=[]
            for f in info['siblings']:
                name=f['rfilename']
                if name.startswith(('assets/','examples/')) or name.endswith('.whl') or name=='.gitattributes':continue
                files.append({'name':name,'size':f.get('size'),'sha256':f.get('lfs',{}).get('sha256')})
            manifest['models'].append({'repo':repo,'revision':info['sha'],'files':files})
        pinned.write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    archive=root/'models/source-archives'/('yue2-'+manifest['source_commit']+'.zip')
    fetch('https://codeload.github.com/multimodal-art-projection/YuE/zip/'+manifest['source_commit'],archive)
    vendor=root/'vendor/YuE2';vendor.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(archive) as z:
        prefix=z.namelist()[0].split('/')[0]+'/'
        for name in z.namelist():
            relative=name.removeprefix(prefix)
            if not relative or name.endswith('/'):continue
            target=(vendor/relative).resolve();assert target.is_relative_to(vendor.resolve())
            target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(z.read(name))
    print('SOURCE_READY',manifest['source_commit'],flush=True)
    for model in manifest['models']:
        for f in model['files']:
            fetch('https://huggingface.co/'+model['repo']+'/resolve/'+model['revision']+'/'+f['name'],models/model['repo'].split('/')[-1]/f['name'],f['sha256'],f['size'])
    result={'source_commit':manifest['source_commit'],'models':[]}
    for m in manifest['models']:
        item={**m,'files':[]}
        for f in m['files']:
            p=models/m['repo'].split('/')[-1]/f['name']
            with p.open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
            item['files'].append({**f,'verified_sha256':digest})
        result['models'].append(item)
    (models/'verified-manifest.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print('YUE2_ALL_ASSETS_READY',flush=True)
if __name__=='__main__':main()
