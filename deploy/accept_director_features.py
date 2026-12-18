"""Low-step integration checks; this is not a visual quality benchmark."""
import copy,json,time,uuid,subprocess,base64
from pathlib import Path
import requests
root=Path('/data/bld/ai-music');base='http://127.0.0.1:18080/api/v1';s=requests.Session();s.headers['X-Music-Client']='web';s.post(base+'/login',json={'username':'admin','password':(root/'data/initial-admin-password.txt').read_text().strip()}).raise_for_status()
record=json.loads((root/'data/director-native-acceptance.json').read_text());cid=record['canvas_id'];original=s.get(base+'/studio/canvases/'+cid).json();template=copy.deepcopy(original['document']['nodes'][0]['director_state']);catalog=s.get(record['scope']+'/schema').json()['schemas'];results=[];destination=root/'data/director-feature-acceptance.json'
def save():destination.write_text(json.dumps(results,ensure_ascii=False,indent=2))
def defaults(klass):
    result={}
    for k,v in {**catalog[klass]['input']['required'],**catalog[klass]['input'].get('optional',{})}.items():
        if not(isinstance(v[0],list) or v[0] in ('INT','FLOAT','BOOLEAN','STRING')):continue
        meta=v[1] if len(v)>1 else {}
        if 'default' in meta:result[k]=meta['default']
        elif isinstance(v[0],list) and v[0]:result[k]=v[0][0]
    return result
def fresh():
    state=copy.deepcopy(template);timeline=json.loads(state['widgets']['timeline_data']);timeline['segments']=timeline['segments'][:1];timeline['totalFrames']=56;timeline['runSelectEnabled']=False;timeline['runSelection']=[];timeline['output']['continuityEnabled']=False;state['widgets'].update(total_frames=56,seed=945,steps=2,timeline_data=json.dumps(timeline));state['addons']={};return state
def task(state,key):state['widgets']['task_type']=next(x for x in catalog['MiniMaxH3Director']['input']['required']['task_type'][0] if x.startswith(key+' '))
def timeline_change(state,fn):
    t=json.loads(state['widgets']['timeline_data']);fn(t);state['widgets']['timeline_data']=json.dumps(t)
def run_case(name,state):
    current=s.get(base+'/studio/canvases/'+cid).json();nid='accept-'+uuid.uuid4().hex[:16];node={'id':nid,'kind':'director','x':1700+len(results)*1350,'y':100,'width':1200,'height':1050,'text':name,'director_state':state};current['document']['nodes'].append(node)
    r=s.put(base+'/studio/canvases/'+cid,json={'version':current['version'],'title':current['title'],'document':current['document']});r.raise_for_status();scope=base+'/studio/canvases/'+cid+'/director-native/'+nid
    r=s.post(scope+'/run',json={'version':r.json()['version'],'request_id':uuid.uuid4().hex});r.raise_for_status();jid=r.json()['job_id'];entry={'case':name,'node_id':nid,'job_id':jid,'state':'queued'};results.append(entry);save();print('START',name,jid,flush=True)
    deadline=time.monotonic()+1500
    while time.monotonic()<deadline:
        rows=s.get(scope+'/runs').json()['items'];row=next(x for x in rows if x['job_id']==jid)
        if row['state'] not in ('queued','running'):
            entry.update(state=row['state'],error=row.get('error'),exports=[x['name'] for x in row.get('exports',[])])
            if row.get('asset'):
                video=root/'data/video/jobs'/jid/'video.mp4';p=subprocess.run(['ffprobe','-v','error','-show_entries','format=duration:stream=codec_type,width,height','-of','json',str(video)],capture_output=True,text=True);entry['probe']=json.loads(p.stdout)
            save();print('END',name,row['state'],row.get('error'),flush=True);return scope,entry
        time.sleep(3)
    raise TimeoutError(name)

# Verify the new runtime before launching feature checks.
while True:
    status=s.get(record['scope']+'/runs').json()['items'][0]
    if status['state'] not in ('queued','running'):break
    time.sleep(3)
print('NEW_RUNTIME_BASE',status['state'],status.get('error'),flush=True)
if status['state']!='succeeded':raise RuntimeError('Native runtime baseline failed')

state=fresh();state['addons']['semantic_bridge']={'enabled':True,'widgets':defaults('MiniMaxH3DirectorSemanticBridge')};run_case('Semantic Bridge',state)
state=fresh();w=defaults('MiniMaxH3DirectorSelfLift');w.update(highres_steps=1,lowres_scale=.8);state['addons']['selflift']={'enabled':True,'widgets':w};run_case('SelfLift',state)
state=fresh();w=defaults('MiniMaxH3DirectorRefine');w.update(mode='refine',passes=1);state['addons']['refine']={'enabled':True,'widgets':w,'sampling':{'scheduler':'simple','steps':2,'denoise':.3}};refine_scope,entry=run_case('Refine',state)
if entry['state']=='succeeded':
    current=s.get(base+'/studio/canvases/'+cid).json();n=next(n for n in current['document']['nodes'] if n['id']==entry['node_id']);w=n['director_state']['widgets'];r=s.post(refine_scope+'/proxy/minimax/director/first_pass_cache_status',json={**w,'node_id':'1'});entry['cache_http']=r.status_code;entry['cache_status']=r.json();save()
state=fresh();w=defaults('MiniMaxH3DirectorRefine');w.update(mode='upscale',upscale_method='nvidia_rtx_vsr',megapixels=.4096,width=640,height=640);state['addons']['refine']={'enabled':True,'widgets':w,'sampling':{'scheduler':'simple','steps':2,'denoise':.2}}
try:run_case('NVIDIA RTX VSR',state)
except requests.HTTPError as exc:results.append({'case':'NVIDIA RTX VSR','error':str(exc)});save()
state=fresh();w=defaults('MiniMaxH3DirectorFaceRefine');w.update(canvas_width=256,canvas_height=256,steps=2);state['addons']['face_refine']={'enabled':True,'widgets':w};timeline_change(state,lambda t:t['segments'][0].update(prompt='A close portrait of a smiling adult woman in a well lit studio, natural face, looking at camera.'));run_case('FaceRefine (detector/runtime smoke)',state)

# Own reference image and source video exercise the same upload/view tool routes as the editor.
source=root/'data/video/jobs'/record['job_id']/'video.mp4';image=root/'data/director-reference.png';subprocess.run(['ffmpeg','-v','error','-y','-i',str(source),'-frames:v','1',str(image)],check=True)
proxy=record['scope']+'/proxy'
with image.open('rb') as stream:r=s.post(proxy+'/upload/image',files={'image':('reference.png',stream,'image/png')});r.raise_for_status();uploaded=r.json()
state=fresh();task(state,'r2v');timeline_change(state,lambda t:(t['global'].update(taskType=state['widgets']['task_type']),t['segments'][0].update(prompt='@图1, a blue ceramic cup by the same window, still close shot.',refs=[{'index':0,'slot':0,'imageFile':uploaded['name'],'fileName':uploaded['name'],'type':'input','subfolder':''}])));run_case('R2V image reference',state)
with source.open('rb') as stream:r=s.post(proxy+'/minimax/director/upload_chunk',data={'filename':'source.mp4','upload_id':uuid.uuid4().hex,'chunk_index':'0','total_chunks':'1'},files={'chunk':('source.mp4',stream,'video/mp4')});r.raise_for_status();video=r.json()
descriptor={'videoFile':video['name'],'fileName':video['name'],'type':'input','subfolder':''}
r=s.post(proxy+'/minimax/director/probe_video',json=descriptor);results.append({'case':'video probe','http':r.status_code,'response':r.json()});save()
r=s.post(proxy+'/minimax/director/detect_shots',json={'clips':[descriptor],'frameRate':24,'totalFrames':124});results.append({'case':'smart shot detection','http':r.status_code,'response':r.json() if 'json' in r.headers.get('content-type','') else r.text[:300]});save()
state=fresh();task(state,'v2v');timeline_change(state,lambda t:(t['global'].update(taskType=state['widgets']['task_type'],video=descriptor,videoClips=[descriptor],timelineMode='video'),t['segments'][0].update(prompt='Keep the same cup, make the window light slightly warmer.')));run_case('V2V source edit',state)
print('FEATURE_CHECKS_FINISHED',flush=True)
