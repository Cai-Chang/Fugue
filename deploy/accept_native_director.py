"""Live API acceptance. Uses the existing admin credential file without logging it."""
import json,time,uuid
from pathlib import Path
import requests
root=Path('/data/bld/ai-music');s=requests.Session();s.headers['X-Music-Client']='web';base='http://127.0.0.1:18080/api/v1'
r=s.post(base+'/login',json={'username':'admin','password':(root/'data/initial-admin-password.txt').read_text().strip()});r.raise_for_status()
r=s.post(base+'/studio/canvases',json={'title':'导演原生时间轴 · 接入验收'});r.raise_for_status();cid=r.json()['id'];nid='native-director';doc={'nodes':[{'id':nid,'kind':'director','x':160,'y':120,'width':1200,'height':1050}],'edges':[]}
r=s.put(base+'/studio/canvases/'+cid,json={'title':'导演原生时间轴 · 接入验收','version':0,'document':doc});r.raise_for_status()
scope=base+'/studio/canvases/'+cid+'/director-native/'+nid
catalog=s.get(scope+'/schema').json()['schemas'];schema=catalog['MiniMaxH3Director'];w={}
for k,v in {**schema['input']['required'],**schema['input']['optional']}.items():
    meta=v[1] if len(v)>1 else {}
    if isinstance(v[0],list) or v[0] in ('INT','FLOAT','BOOLEAN','STRING'):
        if 'default' in meta:w[k]=meta['default']
        elif isinstance(v[0],list) and v[0]:w[k]=v[0][0]
w.update(task_type=next(x for x in schema['input']['required']['task_type'][0] if x.startswith('t2v ')),width=320,height=320,ref_max_size=320,total_frames=112,steps=2,seed=4252)
timeline={'version':5,'timelineMode':'prompt_batch','editMode':'segment','frameRate':24,'totalFrames':112,'global':{'taskType':w['task_type'],'commonEnabled':False,'prompt':''},'output':{'mode':'fixed','width':320,'height':320,'exportMode':'segments','audioMode':'generate','continuityEnabled':True,'continuityMode':'guide','continuityOverlapFrames':5,'continuityRedraw':.1,'continuityKeepTail':True},'segments':[{'id':str(i),'start':i*56,'length':56,'frameCount':56,'durationSec':56/24,'prompt':prompt,'continuityFromPrev':i>0} for i,prompt in enumerate(['A blue ceramic cup on a wooden table by a window, quiet room tone, static close shot.','The same blue ceramic cup and wooden table, soft window light, a gentle slow camera movement, quiet room tone.'])]}
w['timeline_data']=json.dumps(timeline);doc['nodes'][0]['director_state']={'widgets':w,'addons':{}}
r=s.put(base+'/studio/canvases/'+cid,json={'title':'导演原生时间轴 · 接入验收','version':1,'document':doc});r.raise_for_status()
r=s.post(scope+'/run',json={'version':2,'request_id':uuid.uuid4().hex});r.raise_for_status();jid=r.json()['job_id']
record={'canvas_id':cid,'node_id':nid,'job_id':jid,'url':'http://192.168.210.10:18080/canvas.html?id='+cid,'scope':scope};(root/'data/director-native-acceptance.json').write_text(json.dumps(record));print(json.dumps(record),flush=True)
print('SUBMITTED',flush=True)
