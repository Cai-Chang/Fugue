"""Fetch only pinned upstream source for ABC support/tests, not model weights."""
import hashlib,urllib.request,zipfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
COMMIT='1116bea76032bee5668e5f097294d082fa0b84f0'
SHA256='0f56a66d74a0cd1372fd542f97d273aa5f4a09465ecc0937cbcde4841fd8d7d4'

def main():
    archive=ROOT/'models/source-archives'/('yue2-'+COMMIT+'.zip')
    archive.parent.mkdir(parents=True,exist_ok=True)
    if not archive.exists():
        req=urllib.request.Request('https://codeload.github.com/multimodal-art-projection/YuE/zip/'+COMMIT,headers={'User-Agent':'Fugue-source-setup'})
        with urllib.request.urlopen(req,timeout=120) as response:archive.write_bytes(response.read())
    if hashlib.sha256(archive.read_bytes()).hexdigest()!=SHA256:raise ValueError('Upstream source archive hash mismatch')
    dest=ROOT/'vendor/YuE2';dest.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(archive) as z:
        prefix=z.namelist()[0].split('/')[0]+'/'
        for info in z.infolist():
            relative=info.filename.removeprefix(prefix)
            if not relative or info.is_dir():continue
            target=(dest/relative).resolve()
            if not target.is_relative_to(dest.resolve()):raise ValueError('Unsafe archive path')
            target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(z.read(info))
    print('Pinned YuE2 source ready:',COMMIT)

if __name__=='__main__':main()
