import os,tempfile
from pathlib import Path
folder=Path(__file__).resolve().parents[1]/'runtime/test-runs';folder.mkdir(parents=True,exist_ok=True)
os.environ['MUSIC_DATA']=tempfile.mkdtemp(prefix='yue2-suite-',dir=folder)
os.environ['MUSIC_ADMIN_PASSWORD']='test-secret'
