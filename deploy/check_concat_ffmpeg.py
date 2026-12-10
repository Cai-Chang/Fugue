"""Real CPU concat acceptance on generated colored fixtures, never user video files."""
import asyncio,hashlib,importlib.util,json,sqlite3,subprocess,sys,tempfile,time
from pathlib import Path
from contextlib import contextmanager

module_path=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else Path(__file__).resolve().parents[1]/'app/canvas_concat.py'
spec=importlib.util.spec_from_file_location('fugue_concat_acceptance',module_path);mod=importlib.util.module_from_spec(spec);sys.modules[spec.name]=mod;spec.loader.exec_module(mod)
ffmpeg,ffprobe=mod.binaries();assert ffmpeg and ffprobe,'FFmpeg and FFprobe required'
folder=Path(tempfile.mkdtemp(prefix='concat-acceptance-',dir=module_path.parents[1]/'runtime' if (module_path.parents[1]/'runtime').is_dir() else module_path.parent));first=folder/'red.mp4';second=folder/'blue.mp4'
def cmd(args):return subprocess.run([ffmpeg,'-nostdin','-v','error','-y',*args],capture_output=True,check=True,timeout=45)
cmd(['-f','lavfi','-i','color=c=red:s=320x180:r=24:d=1','-f','lavfi','-i','sine=frequency=440:sample_rate=44100:duration=1','-c:v','libx264','-preset','ultrafast','-threads','2','-c:a','aac','-shortest',str(first)])
cmd(['-f','lavfi','-i','color=c=blue:s=180x320:r=25:d=1.5','-c:v','libx264','-preset','ultrafast','-threads','2','-an',str(second)])
before=[hashlib.sha256(p.read_bytes()).hexdigest() for p in (first,second)]
@contextmanager
def db():
    c=sqlite3.connect(folder/'fixture.db');c.row_factory=sqlite3.Row
    try:yield c;c.commit()
    finally:c.close()
with db() as c:
    c.execute('CREATE TABLE video_jobs(id TEXT PRIMARY KEY,state TEXT,stage TEXT,progress INTEGER,error TEXT,input TEXT,output TEXT,cancel INTEGER,updated REAL)')
    for jid,cancel in [('run',0),('cancel',1)]:c.execute('INSERT INTO video_jobs VALUES(?,?,?,?,?,?,?,?,?)',(jid,'running','test',0,None,'{}',None,cancel,time.time()))
def update(jid,**values):
    with db() as c:c.execute('UPDATE video_jobs SET '+','.join(k+'=?' for k in values)+' WHERE id=?',(*values.values(),jid))
settings={'ratio':'16:9','resolution':'720P','fps':30,'audio':'keep'}
data={'kind':'video','operation':'concat','concat_clips':[{'path':str(p),'name':p.name} for p in (first,second)],'concat_settings':settings}
asyncio.run(mod.execute(folder,db,'run',data,update,{}))
with db() as c:row=c.execute("SELECT * FROM video_jobs WHERE id='run'").fetchone();assert row['state']=='succeeded',dict(row)
output=Path(row['output']);meta=mod.probe(output,ffprobe);assert meta['width']==1280 and meta['height']==720 and meta['audio'] and abs(meta['duration']-2.5)<.3,meta
def pixel(t):return list(cmd(['-ss',str(t),'-i',str(output),'-vf','crop=2:2:iw/2:ih/2,scale=1:1','-frames:v','1','-pix_fmt','rgb24','-f','rawvideo','pipe:1']).stdout)
r=pixel(.4);b=pixel(1.8);assert r[0]>150 and r[2]<80 and b[2]>150 and b[0]<80,(r,b)
assert before==[hashlib.sha256(p.read_bytes()).hexdigest() for p in (first,second)]
assert not list((folder/'video/jobs/run').glob('segment-*'))
asyncio.run(mod.execute(folder,db,'cancel',data,update,{}))
with db() as c:assert c.execute("SELECT state FROM video_jobs WHERE id='cancel'").fetchone()[0]=='canceled'
print('REAL_FFMPEG_CONCAT_PASS',json.dumps({'duration':meta['duration'],'size':[meta['width'],meta['height']],'audio':meta['audio'],'red_then_blue':True,'originals_unchanged':True,'cancel_verified':True,'temporary_segments_removed':True}))
