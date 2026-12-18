"""Run actual second-stage acceptance on a private H3 draft, without changing user projects."""
import json,os,sys,time,subprocess,uuid
from pathlib import Path
root=Path('/data/bld/ai-music');stage=Path('/data/bld/open-h3-regenerate/probe/app')
sys.path.insert(0,str(stage));cfg=json.loads((root/'config/h3-service.json').read_text())
os.chdir(cfg['backend']);sys.path.insert(0,cfg['backend']);os.environ.update(cfg['environment'])
from license_policy import require_license
require_license('model',provider='local-minimax-h3')
from models import local_h3 as h3
from open_h3_bridge import regenerate
record=Path('/data/bld/open-h3-regenerate/acceptance.json');items=[]
source=Path(sys.argv[1]);resolutions=sys.argv[2:] or ['1080P']
for resolution in resolutions:
    folder=root/'data/video/jobs'/('accept-open-h3-'+uuid.uuid4().hex);folder.mkdir(parents=True)
    draft=folder/'draft-768p.mp4'
    subprocess.run(['ffmpeg','-v','error','-y','-i',str(source),'-t','5','-vf','fps=24','-c:v','libx264','-crf','17','-c:a','aac',str(draft)],check=True)
    request={'ratio':'16:9','resolution':resolution,'prompt':'The same woman in the same white dress, preserve the original scene, identity, motion and lighting. Natural realistic details.','seed':42,'output':str(folder/'video.mp4')}
    item={'resolution':resolution,'folder':str(folder),'state':'running','started':time.time()};items.append(item);record.write_text(json.dumps(items))
    print('START',resolution,folder,flush=True)
    try:
        regenerate(h3,request,lambda s,p:print('STAGE',s,p,flush=True))
        p=subprocess.run(['ffprobe','-v','error','-show_streams','-show_format','-of','json',request['output']],capture_output=True,text=True,check=True)
        v=json.loads(p.stdout);item.update(state='succeeded',probe={'streams':[{k:s.get(k) for k in ['codec_type','width','height','nb_frames','r_frame_rate']} for s in v['streams']],'duration':v['format']['duration']})
    except Exception as exc:item.update(state='failed',error=str(exc));print('ERROR',repr(exc),flush=True)
    item['ended']=time.time();record.write_text(json.dumps(items));print('END',item,flush=True)
