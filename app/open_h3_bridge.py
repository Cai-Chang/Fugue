"""Second stage in the existing H3 task; same GPU lease and private endpoint."""
import json,os,time,shutil,subprocess
from pathlib import Path
from contextlib import contextmanager

def regenerate(h3,request,report):
    import requests
    from open_h3_graph import build_graph
    cfg=json.loads(Path(os.environ.get('FUGUE_OPEN_H3_CONFIG','/data/bld/open-h3-regenerate/config.json')).read_text())
    if not Path(cfg['verified']).is_file():raise RuntimeError('Open-H3-Regenerate 模型尚未校验完成')
    target=Path(request['output']);folder=target.parent;request={**request,'draft':str(folder/'draft-768p.mp4')}
    graph=build_graph(h3.WORKFLOWS,request,'fugue-regen/'+folder.name,cfg['resources'])
    original=h3.subprocess.Popen
    def launch(args,*a,**kw):
        if isinstance(args,list) and any('run_h3_comfy.py' in str(x) for x in args):
            args=list(args);kw['cwd']=cfg['comfy_root']
            if '--whitelist-custom-nodes' in args:
                i=args.index('--whitelist-custom-nodes');args[i+1:i+1]=cfg['custom_nodes']
            else:args+=['--whitelist-custom-nodes',*cfg['custom_nodes']]
            args[args.index('--extra-model-paths-config')+1]=cfg['model_paths']
            env={**kw.get('env',os.environ)};env['PYTHONPATH']='/data/bld/director/native-python-packages:/data/bld/director/python-packages'+(':'+env['PYTHONPATH'] if env.get('PYTHONPATH') else '')
            env.update(XDG_CACHE_HOME='/data/bld/open-h3-regenerate/cache',TORCH_HOME='/data/bld/open-h3-regenerate/cache/torch',TRITON_CACHE_DIR='/data/bld/open-h3-regenerate/cache/triton');kw['env']=env
        return original(args,*a,**kw)
    h3.subprocess.Popen=launch
    try:
        with requests.Session() as session,h3._h3_endpoint(session,folder,lambda s,p,*_:report('regen_loading',55),reference=True) as base:
            try:
                h3.validate_h3_graph_nodes(session,base,graph)
                response=session.post(base+'/prompt',json={'prompt':graph,'client_id':folder.name},timeout=45)
                if not response.ok:raise RuntimeError('高清工作流参数错误：'+response.text[:800])
                prompt_id=response.json()['prompt_id'];deadline=time.monotonic()+14000
                report('regen_sampling',60)
                while time.monotonic()<deadline:
                    h3.check_image_cancelled()
                    try:
                        response=session.get(base+'/history/'+prompt_id,timeout=(5,90));response.raise_for_status();history=response.json().get(prompt_id,{})
                    except (requests.Timeout,requests.ConnectionError):time.sleep(2);continue
                    item=h3._history_video(history)
                    if item:break
                    time.sleep(2)
                else:raise TimeoutError('高清重生成超时，原始 768P 已保留')
                report('regen_encoding',93)
                silent=folder/'regenerated-silent.mp4'
                with session.get(base+'/view',params=item,stream=True,timeout=(10,120)) as r:
                    r.raise_for_status()
                    with silent.open('wb') as f:
                        for block in r.iter_content(1024*1024):f.write(block)
            finally:
                for p in folder.glob('.h3-task-*/comfy.log'):
                    shutil.copyfile(p,folder/'open-h3-engine.log')
        # Keep the draft's soundtrack rather than generating another voice.
        result=subprocess.run(['ffmpeg','-v','error','-y','-i',str(silent),'-i',request['draft'],'-map','0:v:0','-map','1:a:0?','-c','copy','-movflags','+faststart',str(target)],capture_output=True,text=True)
        if result.returncode:raise RuntimeError('高清音视频封装失败：'+result.stderr[-500:])
        silent.unlink(missing_ok=True)
        (folder/'open-h3-summary.json').write_text(json.dumps({'engine':'open-h3-regenerate','resolution':request['resolution'],'source':'draft-768p.mp4','steps':3,'start_sigma':0.8,'original_audio':True}))
    finally:h3.subprocess.Popen=original
