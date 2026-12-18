"""Isolated Director adapter; existing H3 licensing, GPU lease and watchdog stay active."""
import json,os,sys,re,shutil,time
from contextlib import contextmanager
from pathlib import Path

def build_graph(workflows,schemas,prompt,first,last,references,width,height,seconds,seed,prefix):
    """Execute the actual upstream node, using only fixed loader/group/save nodes."""
    base=json.loads((Path(workflows)/('reference.json' if references else 'start_end.json')).read_text())
    graph={k:base[k] for k in ('model','clip','video_vae','audio_vae')}
    inputs={}
    for k,spec in schemas['MiniMaxH3Director']['input']['required'].items():
        meta=spec[1] if len(spec)>1 else {}
        if 'default' in meta:inputs[k]=meta['default']
    prompt=re.sub(r'参考图([1-9][0-9]*)',lambda m:'<Picture '+m[1]+'>',prompt)
    task='r2v' if references else 'fl2v' if last else 'i2v' if first else 't2v'
    choices=schemas['MiniMaxH3Director']['input']['required']['task_type'][0]
    inputs.update({k:[k,0] for k in ('model','clip','video_vae','audio_vae')})
    inputs.update(task_type=next(x for x in choices if x.startswith(task+' ')),global_prompt='',width=width,height=height,ref_max_size=max(width,height),total_frames=round(seconds*24)+(5-round(seconds*24)%17)%17,seed=seed,timeline_data='',steps=25,sampler='res_multistep',scheduler='simple',cache_name='fugue-private')
    group={'prompt':prompt,'duration_sec':seconds}
    for i,name in enumerate(references):
        graph[f'ref{i}']={'class_type':'LoadImage','inputs':{'image':name}}
        group[f'ref_images.ref_image_{i}']=[f'ref{i}',0]
    for role,name in [('first_frame',first),('last_frame',last)]:
        if name:
            graph[role]={'class_type':'LoadImage','inputs':{'image':name}};group[role]=[role,0]
    if references:group['ref_image_size']='match'
    graph['group']={'class_type':'MiniMaxH3DirectorGroupReferenceToVideo' if references else 'MiniMaxH3DirectorGroupImageToVideo','inputs':group}
    inputs['r2v_groups' if references else 'i2v_groups']=['group',0]
    graph['director']={'class_type':'MiniMaxH3Director','inputs':inputs}
    graph['video']={'class_type':'CreateVideo','inputs':{'images':['director',0],'audio':['director',1],'fps':['director',2]}}
    graph['92']={'class_type':'SaveVideo','inputs':{'video':['video',0],'filename_prefix':prefix,'format':'auto','codec':'auto'}}
    return graph

def main():
    request=json.loads(Path(sys.argv[1]).read_text())
    cfg=json.loads(Path(os.environ['FUGUE_H3_CONFIG']).read_text())
    dc=json.loads(Path(os.environ.get('FUGUE_DIRECTOR_CONFIG','/data/bld/director/config.json')).read_text())
    os.chdir(cfg['backend']);sys.path.insert(0,cfg['backend']);os.environ.update(cfg['environment'])
    from license_policy import require_license
    require_license('model',provider='local-minimax-h3')
    from models import local_h3 as h3
    original=h3.subprocess.Popen
    children=[]
    def launch(args,*a,**kw):
        if isinstance(args,list) and any('run_h3_comfy.py' in str(v) for v in args):
            args=list(args);kw['cwd']=dc.get('native_comfy_root',dc['comfy_root']) if request.get('director_native') else dc['comfy_root']
            if '--whitelist-custom-nodes' in args:args[args.index('--whitelist-custom-nodes')+1:args.index('--whitelist-custom-nodes')+1]=['fugue-director','fugue-director-delivery']
            else:args+=['--whitelist-custom-nodes','fugue-director','comfyui-h3-sequence-support']
            if request.get('director_native'):
                persistent=Path(dc['control_root'])
                kw['env']={**kw.get('env',os.environ),'YOLO_CONFIG_DIR':'/data/bld/director/cache/ultralytics','PYTHONPATH':('/data/bld/director/native-python-packages'+os.pathsep if dc.get('native_comfy_root') else '')+'/data/bld/director/python-packages'+(os.pathsep+kw.get('env',os.environ).get('PYTHONPATH','') if kw.get('env',os.environ).get('PYTHONPATH') else '')}
                kw['env'].update(XDG_CACHE_HOME='/data/bld/director/cache',TRITON_CACHE_DIR='/data/bld/director/cache/triton',TORCHINDUCTOR_CACHE_DIR='/data/bld/director/cache/torchinductor',TORCH_HOME='/data/bld/director/cache/torch')
                if dc.get('model_paths'):args[args.index('--extra-model-paths-config')+1]=dc['model_paths']
                for flag,name in [('--input-directory','input'),('--output-directory','output')]:
                    args[args.index(flag)+1]=str(persistent/name)
        process=original(args,*a,**kw)
        if isinstance(args,list) and any('run_h3_comfy.py' in str(v) for v in args):children.append(process)
        return process
    h3.subprocess.Popen=launch
    if request.get('director_native'):
        original_endpoint=h3._h3_endpoint
        @contextmanager
        def preserved_endpoint(session,work_parent,*args,**kwargs):
            with original_endpoint(session,work_parent,*args,**kwargs) as base:
                try:yield base
                finally:
                    for log in Path(work_parent).glob('.h3-task-*/comfy.log'):
                        try:shutil.copyfile(log,Path(work_parent)/'director-engine.log')
                        except OSError:pass
        h3._h3_endpoint=preserved_endpoint
    def progress(stage,percent,*args):print(json.dumps({'stage':stage,'percent':percent}),flush=True)
    original_event=h3._report_progress_event
    def event(raw,prompt_id,node_types,report):
        try:value=json.loads(raw)
        except (ValueError,TypeError):return
        if isinstance(value,dict) and value.get('type')=='progress':
            data=value.get('data',{})
            if data.get('prompt_id')==prompt_id and data.get('max',0)>0:
                report('sampling',min(87,10+int(77*data.get('value',0)/data['max'])));return
        if request.get('director_native') and isinstance(value,dict) and value.get('type')=='minimax_director_progress':
            data=value.get('data',{});safe={k:data[k] for k in ('phase','phase_label','phase_value','phase_max','overall_value','overall_max','segment','segment_total','timeline_segment','partial_run') if k in data}
            Path(request['output']).with_name('director-progress.json').write_text(json.dumps(safe))
        original_event(raw,prompt_id,node_types,report)
    h3._report_progress_event=event
    if request.get('director_native'):
        import requests
        from director_native import build_graph as native_graph
        state=request['director_native'];folder=Path(request['output']).parent;job=folder.name
        catalog=json.loads(Path(__file__).with_name('static').joinpath('director-native/catalog.json').read_text())
        graph=native_graph(h3.WORKFLOWS,catalog,state,'fugue/'+job,request['director_cache'],dc.get('resources'))
        def wait_native(session,base,prompt_id,connection):
            deadline=time.monotonic()+7000;next_history=0;types={k:v['class_type'] for k,v in graph.items()}
            while time.monotonic()<deadline:
                h3.check_image_cancelled()
                if children and children[-1].poll() is not None:raise RuntimeError('导演推理服务已退出，请检查本任务的导演引擎日志')
                if time.monotonic()>=next_history:
                    try:
                        response=session.get(base+'/history/'+prompt_id,timeout=(5,60));response.raise_for_status();result=response.json().get(prompt_id,{})
                        status=result.get('status',{})
                        if status.get('status_str')=='error':h3._history_video(result)
                        if status.get('completed'):
                            for key in ('92','first-pass-save'):
                                if key not in result.get('outputs',{}):continue
                                for value in result['outputs'][key].get('videos',[])+result['outputs'][key].get('images',[]):
                                    if value.get('type')=='output' and value.get('filename','').endswith('.mp4'):return value,result
                            raise RuntimeError('导演时间轴已结束，但没有可交付的 MP4')
                    except (requests.Timeout,requests.ConnectionError):pass
                    next_history=time.monotonic()+2
                delay=max(0,next_history-time.monotonic())
                if connection is None:time.sleep(min(delay,2));continue
                try:raw=connection.recv(timeout=delay)
                except TimeoutError:continue
                except (OSError,h3.WebSocketException):connection=None;continue
                event(raw,prompt_id,types,progress)
            raise TimeoutError('导演时间轴超过本轮最长执行时间，可使用已保存的分段缓存重试')
        with requests.Session() as session,h3._h3_endpoint(session,folder,progress,reference=True) as base:
            h3.validate_h3_graph_nodes(session,base,graph)
            with h3._progress_connection(base,job) as connection:
                response=session.post(base+'/prompt',json={'prompt':graph,'client_id':job},timeout=30)
                if not response.ok:
                    (folder/'director-validation-error.json').write_text(response.text)
                    raise RuntimeError('原生导演参数校验失败：'+response.text[:1800])
                prompt_id=response.json()['prompt_id'];progress('queued',0)
                video,history=wait_native(session,base,prompt_id,connection)
            reports='\n'.join(t for value in history.get('outputs',{}).values() for t in value.get('text',[]) if isinstance(t,str))
            (folder/'director-summary.json').write_text(json.dumps({'awaiting_confirmation':'未二采' in reports},ensure_ascii=False))
            (folder/'director-report.txt').write_text(reports)
            extras=folder/'exports';extras.mkdir(exist_ok=True);manifest=[]
            for output in history.get('outputs',{}).values():
                for item in output.get('videos',[])+output.get('images',[]):
                    if item.get('type')!='output' or not item.get('filename','').lower().endswith('.mp4'):continue
                    filename=Path(item['filename']).name
                    if any(x['name']==filename for x in manifest):continue
                    result=session.get(base+'/view',params={k:item.get(k,'') for k in ('filename','subfolder','type')},timeout=120);result.raise_for_status();(extras/filename).write_bytes(result.content);manifest.append({'name':filename})
            (folder/'director-exports.json').write_text(json.dumps(manifest))
            with session.get(base+'/view',params=video,stream=True,timeout=(5,120)) as response:
                response.raise_for_status()
                with Path(request['output']).open('wb') as target:
                    for chunk in response.iter_content(1024*1024):target.write(chunk)
        return
    if request.get('check'):
        import requests
        with requests.Session() as session,h3._h3_endpoint(session,Path(request['folder']),progress,reference=True) as base:
            r=session.get(base+'/object_info',timeout=30);r.raise_for_status();schemas=r.json()
            required=['MiniMaxH3Director','MiniMaxH3DirectorGroupReferenceToVideo','MiniMaxH3DirectorGroupImageToVideo']
            assert all(k in schemas for k in required),'Director nodes failed to load'
            Path(request['folder'],'director-schemas.json').write_text(json.dumps({k:schemas[k] for k in required}))
            print(json.dumps({'ready':True,'revision':dc['revision']}),flush=True)
        return
    schemas=json.loads(Path(dc['schemas']).read_text())
    h3.H3_RESOLUTIONS['768P']=768
    def adapter(prompt,image,ratio,duration,seed,prefix,resolution='768P',*,last_image=None,reference_images=None):
        width,height=h3.h3_native_size(h3.h3_delivery_size(ratio,resolution))
        return build_graph(h3.WORKFLOWS,schemas,prompt,image,last_image,list(reference_images or []),width,height,duration,seed,prefix)
    h3.build_h3_graph=adapter
    print(json.dumps({'director_revision':dc['revision']}),flush=True)
    h3.generate_h3_video(prompt=request['prompt'],image_path=request.get('first'),last_image_path=request.get('last'),reference_image_paths=request.get('references',[]),save_path=request['output'],ratio=request['ratio'],resolution=request['resolution'],duration=request['duration'],seed=request['seed'],progress_callback=progress)

if __name__=='__main__':
    try:main()
    except BaseException:
        import traceback
        if len(sys.argv)>1:
            try:Path(sys.argv[1]).with_name('director-bridge-error.log').write_text(traceback.format_exc())
            except OSError:pass
        raise
