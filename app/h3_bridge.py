"""Subprocess bridge to an existing licensed H3 installation, with private task dirs."""
import json,os,sys
from pathlib import Path

def build_graph(workflows,prompt,first,last,references,width,height,seconds,seed,prefix):
    graph=json.loads((Path(workflows)/('reference.json' if references else 'start_end.json')).read_text())
    condition=graph['condition']['inputs']
    condition.update(prompt=prompt,width=width,height=height,length=round(seconds*24)+(5-round(seconds*24)%17)%17)
    for key in list(condition):
        if key.startswith('ref_images.') or key in ('first_frame','last_frame'):condition.pop(key)
    for key in list(graph):
        if key in ('first','last') or key.startswith('reference_'):graph.pop(key)
    positive=['condition',0]
    for index,name in enumerate(references):
        key=f'reference_{index}';graph[key]={'class_type':'LoadImage','inputs':{'image':name}}
        condition[f'ref_images.ref_image_{index}']=[key,0]
    for role,name,frame in [('first',first,0),('last',last,-1)]:
        if not name:continue
        graph[role]={'class_type':'LoadImage','inputs':{'image':name}}
        if references:
            key=role+'_guide';graph[key]={'class_type':'MiniMaxH3AddGuide','inputs':{'positive':positive,'vae':['video_vae',0],'latent':['condition',1],'image':[role,0],'frame_idx':frame}}
            positive=[key,0]
        else:condition[role+'_frame']=[role,0]
    graph['guider']['inputs']['conditioning']=positive
    graph['noise']['inputs']['noise_seed']=seed
    graph['92']['inputs']['filename_prefix']=prefix
    return graph

def main():
    request=json.loads(Path(sys.argv[1]).read_text())
    config=json.loads(Path(os.environ['FUGUE_H3_CONFIG']).read_text())
    backend=Path(config['backend']);os.chdir(backend);sys.path.insert(0,str(backend));os.environ.update(config['environment'])
    from license_policy import require_license
    require_license('model',provider='local-minimax-h3')
    from models import local_h3 as h3
    if request.get('check'):
        if not h3.h3_configured() or not h3.h3_extended_configured():raise RuntimeError('H3 首尾帧或参考图运行环境未就绪')
        print(json.dumps({'ready':True,'reference_ready':True}),flush=True);return
    # Only this subprocess receives the graph adapter. Existing services are not patched.
    h3.H3_RESOLUTIONS['768P']=768
    def graph_adapter(prompt,image,ratio,duration,seed,prefix,resolution='768P',*,last_image=None,reference_images=None):
        width,height=h3.h3_native_size(h3.h3_delivery_size(ratio,resolution))
        return build_graph(h3.WORKFLOWS,prompt,image,last_image,list(reference_images or []),width,height,duration,seed,prefix)
    h3.build_h3_graph=graph_adapter
    def progress(stage,percent,steps=None):print(json.dumps({'stage':stage,'percent':percent,'steps':steps}),flush=True)
    from h3_resolution import HD
    high=request['resolution'] in HD
    if high:
        config_file=Path(os.environ.get('FUGUE_OPEN_H3_CONFIG','/data/bld/open-h3-regenerate/config.json'))
        if not config_file.is_file() or not Path(json.loads(config_file.read_text())['verified']).is_file():raise RuntimeError('高清重生成服务尚未准备完成')
    destination=str(Path(request['output']).with_name('draft-768p.mp4')) if high else request['output']
    if high and request.get('resume_hd'):
        progress('regen_loading',53)
    else:
        h3.generate_h3_video(prompt=request['prompt'],image_path=request.get('first'),last_image_path=request.get('last'),reference_image_paths=request.get('references',[]),save_path=destination,ratio=request['ratio'],resolution='768P' if high else request['resolution'],duration=request['duration'],seed=request['seed'],progress_callback=(lambda s,p,*a:progress('draft_'+s,int(p*.52))) if high else progress)
    if high:
        from open_h3_bridge import regenerate
        if request['resolution']=='2K' and request['duration']>10:
            from hd_windows import render_pair
            render_pair(request,lambda part,report:regenerate(h3,part,report),progress)
        else:
            regenerate(h3,request,progress)
    print(json.dumps({'done':True}),flush=True)

if __name__=='__main__':main()
