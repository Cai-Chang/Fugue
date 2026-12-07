"""Check a dedicated Linux YuE2 environment and enable research generation."""
import argparse,hashlib,importlib.metadata,json,os,sys
from pathlib import Path

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'vendor/YuE2/src'))

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--enable-research',action='store_true',help='Confirm non-commercial research use and enable YuE2')
    args=p.parse_args()
    if not args.enable_research:raise SystemExit('Use --enable-research only after reviewing the model license and confirming research use.')
    import torch
    from yue2 import YuE2Pipeline
    if not torch.cuda.is_available():raise SystemExit('CUDA is not available in this environment')
    manifest=json.loads((root/'models/yue2/verified-manifest.json').read_text())
    for model in manifest['models']:
        for item in model['files']:
            path=root/'models/yue2'/model['repo'].split('/')[-1]/item['name']
            expected=item.get('verified_sha256') or item.get('sha256')
            with path.open('rb') as stream:actual=hashlib.file_digest(stream,'sha256').hexdigest()
            if expected and actual!=expected:raise ValueError('Model file mismatch: '+item['name'])
    packages={n:importlib.metadata.version(n) for n in ['torch','transformers','numpy','soundfile','tiktoken']}
    (root/'models/yue2/runtime-ready.json').write_text(json.dumps({'packages':packages},indent=2))
    data=Path(os.environ.get('MUSIC_DATA',root/'runtime')).resolve();data.mkdir(parents=True,exist_ok=True)
    (data/'yue2-settings.json').write_text(json.dumps({'enabled':True,'usage_mode':'noncommercial-research'}))
    print('YuE2 research engine configured. Data directory:',data)

if __name__=='__main__':main()
