"""Finish live integration acceptance without rerunning earlier feature cases."""
from pathlib import Path
import json,time,uuid,base64,hashlib,sqlite3,io,zipfile,sys
root=Path('/data/bld/ai-music')
source=(root/'deploy/accept-director-features-v1.py').read_text()
exec(source[:source.index('# Verify the new runtime')])
destination=root/'data/director-completion-acceptance.json';results=[]

state=fresh();state['addons']['vsr']={'enabled':True,'widgets':defaults('MiniMaxH3DirectorRelayVSR')}
scope,entry=run_case('RelayVSR x2',state)
assert entry['state']=='succeeded',entry
stream=next(v for v in entry['probe']['streams'] if v['codec_type']=='video')
assert (stream['width'],stream['height'])==(640,640),stream

def update_node(nid,modify):
    value=s.get(base+'/studio/canvases/'+cid).json();n=next(n for n in value['document']['nodes'] if n['id']==nid);modify(n)
    r=s.put(base+'/studio/canvases/'+cid,json={'version':value['version'],'title':value['title'],'document':value['document']});r.raise_for_status();return r.json()['version']
def existing_run(name,nid):
    value=s.get(base+'/studio/canvases/'+cid).json();scope=base+'/studio/canvases/'+cid+'/director-native/'+nid
    r=s.post(scope+'/run',json={'version':value['version'],'request_id':uuid.uuid4().hex});r.raise_for_status();jid=r.json()['job_id'];entry={'case':name,'node_id':nid,'job_id':jid,'state':'queued'};results.append(entry);save()
    for _ in range(500):
        row=next(r for r in s.get(scope+'/runs').json()['items'] if r['job_id']==jid)
        if row['state'] not in ('queued','running'):
            entry.update(state=row['state'],stage=row['stage'],error=row['error'],exports=[x['name'] for x in row['exports']]);save();print('END',name,entry,flush=True);assert row['state']=='succeeded',entry;return scope,entry
        time.sleep(3)
    raise TimeoutError(name)

# Selected rerun leaves the first segment cache byte-for-byte unchanged.
con=sqlite3.connect(root/'data/music.db');raw=con.execute('SELECT input FROM video_jobs WHERE id=?',(record['job_id'],)).fetchone()[0];cache=json.loads(raw)['director_cache'];con.close()
folder=Path('/data/bld/director/control/output/minimax_seg_cache')/(cache+'_1')
before={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.glob('seg_0000*') if p.is_file()}
assert before,'Missing first segment cache'
def select_second(n):
    st=n['director_state'];t=json.loads(st['widgets']['timeline_data']);t.update(runSelectEnabled=True,runSelection=[1]);t['segments'][1]['prompt']='A close shot of the same blue cup, gentle window light and quiet room tone.';st['widgets']['timeline_data']=json.dumps(t)
update_node(record['node_id'],select_second);scope,entry=existing_run('selected second segment',record['node_id'])
after={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.glob('seg_0000*') if p.is_file()};assert before==after
assert 'seg_0002.mp4' in entry['exports'] and 'seg_0001.mp4' not in entry['exports'],entry
entry['first_segment_cache_unchanged']=True;save()

# Export/import a real image-reference project, including the media bytes.
previous=json.loads((root/'data/director-feature-acceptance.json').read_text());image=next(x for x in previous if x['case']=='R2V image reference');value=s.get(base+'/studio/canvases/'+cid).json();n=next(n for n in value['document']['nodes'] if n['id']==image['node_id']);w=n['director_state']['widgets'];timeline=json.loads(w['timeline_data']);scope=base+'/studio/canvases/'+cid+'/director-native/'+n['id'];proxy=scope+'/proxy/minimax/director/'
r=s.post(proxy+'export_pack',json={'timeline':timeline,'widgets':w});r.raise_for_status();pack=r.json()
if pack.get('zipB64'):data=base64.b64decode(pack['zipB64'])
else:
    r=s.get(proxy+'download_pack',params={'filename':pack['filename']});r.raise_for_status();data=r.content
assert len(data)>100
r=s.post(proxy+'import_pack',files={'pack':('acceptance.mmxpack.zip',data,'application/zip')});r.raise_for_status();imported=r.json();assert imported.get('timeline') and not imported.get('missing'),imported.get('missing')
new_image=imported['timeline']['segments'][0]['refs'][0];assert new_image['imageFile']!=timeline['segments'][0]['refs'][0]['imageFile']
r=s.get(scope+'/proxy/view',params={'filename':new_image['imageFile'],'type':'input'});r.raise_for_status();results.append({'case':'director pack roundtrip','state':'succeeded','bytes':len(data),'reference_image_bytes':len(r.content)});save()

# First queue holds at first pass; second queue reuses it and performs refine.
state=fresh();w=defaults('MiniMaxH3DirectorRefine');w.update(mode='refine',confirm_first_pass=True);state['addons']['refine']={'enabled':True,'widgets':w,'sampling':{'scheduler':'simple','steps':2,'denoise':.3}}
timeline_change(state,lambda t:t['output'].update(exportMode='all'))
scope,entry=run_case('first pass confirmation hold',state);assert entry['state']=='succeeded'
summary=json.loads((root/'data/video/jobs'/entry['job_id']/'director-summary.json').read_text());assert summary['awaiting_confirmation'],summary
nid=entry['node_id'];value=s.get(base+'/studio/canvases/'+cid).json();w=next(n for n in value['document']['nodes'] if n['id']==nid)['director_state']['widgets']
r=s.post(scope+'/proxy/minimax/director/first_pass_cache_status',json={**w,'node_id':'1'});r.raise_for_status();status=r.json();assert status['can_confirm_refine'],status
entry['cache_can_confirm']=True;save();scope,done=existing_run('confirm cached first pass and refine',nid)
summary=json.loads((root/'data/video/jobs'/done['job_id']/'director-summary.json').read_text());assert not summary['awaiting_confirmation'],summary
print('COMPLETION_ACCEPTANCE_PASS',flush=True)
