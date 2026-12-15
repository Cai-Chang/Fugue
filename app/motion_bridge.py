"""Use the installed licensed H3 lifecycle with a real Fun ControlNet patch."""
import hashlib,json,os,re,shutil,signal,subprocess,sys,uuid
from pathlib import Path

def build_graph(workflows,prompt,references,manifest,folder,strength,seed,prefix):
    graph=json.loads((Path(workflows)/'reference.json').read_text())
    condition=graph['condition']['inputs'];condition.update(prompt=prompt,width=manifest['width'],height=manifest['height'],length=manifest['model_frames'])
    for key in list(condition):
        if key.startswith('ref_images.'):condition.pop(key)
    for key in list(graph):
        if key.startswith('reference_'):graph.pop(key)
    for i,name in enumerate(references):
        graph['reference_'+str(i)]={'class_type':'LoadImage','inputs':{'image':name}};condition['ref_images.ref_image_'+str(i)]=['reference_'+str(i),0]
    graph['depth_frames']={'class_type':'FugueLoadDepthSequence','inputs':{'folder':folder,'count':manifest['model_frames'],'width':manifest['width'],'height':manifest['height']}}
    graph['motion_patch']={'class_type':'ModelPatchLoader','inputs':{'name':'minimax_h3_fun_controlnet_union_pruned_int8_convrot.safetensors'}}
    graph['motion_apply']={'class_type':'MiniMaxH3FunControlNetApply','inputs':{'model':['model',0],'model_patch':['motion_patch',0],'vae':['video_vae',0],'control_video':['depth_frames',0],'strength':strength,'start_percent':0.,'end_percent':1.}}
    graph['guider']['inputs']['model']=['motion_apply',0];graph['schedule']['inputs']['model']=['motion_apply',0]
    graph['noise']['inputs']['noise_seed']=seed;graph['92']['inputs']['filename_prefix']=prefix
    if manifest.get('control')=='duo':
        graph['pose_frames']=json.loads(json.dumps(graph['depth_frames']))
        graph['pose_frames']['inputs']['folder']=folder[:-1]+('b' if folder[-1]=='a' else 'a')
        graph['second']=json.loads(json.dumps(graph['motion_apply']))
        graph['second']['inputs'].update(model=['motion_apply',0],control_video=['pose_frames',0],strength=.55*strength)
        graph['motion_apply']['inputs']['strength']=.65*strength
        for k in ('guider','schedule'):graph[k]['inputs']['model']=['second',0]
    return graph

def camera_graph(data,manifest,trajectory,image,prefix):
    def node(kind,**kw):return dict(class_type=kind,inputs=kw)
    w,h=manifest['width'],manifest['height']
    poses=[json.loads(row)['camera'] for row in trajectory.read_text().splitlines()]
    if len(poses)!=manifest['output_frames']:raise ValueError('相机轨迹长度与场景不符')
    matrices=[poses[round(i*(len(poses)-1)/80)] for i in range(81)]
    return {
      'model':node('UNETLoader',unet_name='wan2.1_fun_camera_v1.1_1.3B_bf16.safetensors',weight_dtype='default'),
      'shift':node('ModelSamplingSD3',model=['model',0],shift=8.0),
      'clip':node('CLIPLoader',clip_name='umt5_xxl_fp8_e4m3fn_scaled.safetensors',type='wan'),
      'vae':node('VAELoader',vae_name='wan_2.1_vae.safetensors'),
      'pos':node('CLIPTextEncode',clip=['clip',0],text=data['prompt']),
      'neg':node('CLIPTextEncode',clip=['clip',0],text='变形，静止，画面抖动，文字，水印'),
      'image':node('LoadImage',image=image),
      'vision':node('CLIPVisionLoader',clip_name='clip_vision_h.safetensors'),
      'encode':node('CLIPVisionEncode',clip_vision=['vision',0],image=['image',0],crop='none'),
      'camera':node('FugueCamera',matrices=json.dumps(matrices),width=w,height=h,fov=manifest['fov']),
      'condition':node('WanCameraImageToVideo',positive=['pos',0],negative=['neg',0],vae=['vae',0],width=w,height=h,length=81,batch_size=1,start_image=['image',0],clip_vision_output=['encode',0],camera_conditions=['camera',0]),
      'sample':node('KSampler',model=['shift',0],positive=['condition',0],negative=['condition',1],latent_image=['condition',2],seed=data['seed'],steps=20,cfg=5.,sampler_name='uni_pc',scheduler='simple',denoise=1.),
      'decode':node('VAEDecode',samples=['sample',0],vae=['vae',0]),
      'video':node('CreateVideo',images=['decode',0],fps=16.),
      '92':node('SaveVideo',video=['video',0],filename_prefix=prefix,format='mp4',codec='h264')}

def main():
    def terminate(signum,frame):raise KeyboardInterrupt('Motion task canceled')
    signal.signal(signal.SIGTERM,terminate)
    request,folder=Path(sys.argv[1]),Path(sys.argv[2]);data=json.loads(request.read_text())
    config=json.loads(Path(os.environ['FUGUE_H3_CONFIG']).read_text());images=json.loads(Path(os.environ['FUGUE_IMAGE_CONFIG']).read_text());backend=Path(config['backend']);sys.path.insert(0,str(backend));os.chdir(backend);os.environ.update(config['environment'])
    # Per-child override only; do not patch existing H3 installations/services.
    os.environ['VIDEOCLAW_H3_REFERENCE_ROOT']=images['comfy_root'];os.environ['VIDEOCLAW_H3_PYTHON']=images['h3_python']
    from license_policy import require_license
    require_license('model',provider='local-minimax-h3')
    from models import local_h3 as h3
    import requests
    original_popen=h3.subprocess.Popen;runtime_input=[None]
    def motion_popen(args,*a,**kw):
        # Extend only this isolated runner's existing custom-node allowlist.
        # License checks, GPU leasing and the original watchdog stay intact.
        if isinstance(args,list) and 'main.py' in args and '--disable-all-custom-nodes' in args:
            args=list(args);index=args.index('comfyui-h3-sequence-support')+1;args.insert(index,'fugue_motion_comfy.py')
            if camera:args.insert(index,'fugue_camera.py')
            runtime_input[0]=Path(args[args.index('--input-directory')+1])
        return original_popen(args,*a,**kw)
    h3.subprocess.Popen=motion_popen
    manifest_path=Path(data['manifest_path']);manifest=json.loads(manifest_path.read_text());frames=manifest_path.parent/'frames'
    if manifest['fingerprint']!=data['fingerprint'] or manifest['control']!=data['settings'].get('mode','depth'):raise RuntimeError('控制序列快照不一致')
    camera=manifest['control']=='camera'
    names=[item['name'] for item in manifest['frames']]
    if len(names)!=manifest['model_frames'] or len(names)>365:raise RuntimeError('控制序列帧数无效')
    tag='fugue-motion-'+uuid.uuid4().hex;input_root=Path(images['comfy_root'])/'input';destination=input_root/tag;destination.mkdir(parents=True)
    try:
        for item in ([] if camera else manifest['frames']):
            if not re.fullmatch(r'\d{5}\.png',item['name']):raise RuntimeError('控制序列文件名无效')
            path=frames/item['name']
            if hashlib.sha256(path.read_bytes()).hexdigest()!=item['sha256']:raise RuntimeError('深度序列校验失败，请重新生成控制预览')
            shutil.copy2(path,destination/item['name'])
        def progress(stage,percent,*args):print(json.dumps({'stage':('Wan 相机轨迹 · ' if camera else 'H3 运动控制 · ')+stage,'percent':percent}),flush=True)
        with requests.Session() as session,h3._h3_endpoint(session,folder,progress,reference=True) as base:
            if not runtime_input[0]:raise RuntimeError('运动控制需要受管理的本机H3工作进程')
            shutil.copytree(destination,runtime_input[0]/tag)
            if manifest['control']=='duo':
                aux=runtime_input[0]/(tag[:-1]+('b' if tag[-1]=='a' else 'a'));aux.mkdir()
                for item in manifest['frames']:
                    path=manifest_path.parent/'aux/frames'/item['name']
                    if hashlib.sha256(path.read_bytes()).hexdigest()!=item['pose_sha256']:raise RuntimeError('骨骼序列校验失败')
                    shutil.copy2(path,aux/path.name)
            if camera and hashlib.sha256((manifest_path.parent/'trajectory.jsonl').read_bytes()).hexdigest()!=manifest['trajectory_sha256']:raise RuntimeError('相机轨迹校验失败')
            uploaded=[];job=uuid.uuid4().hex
            for i,ref in enumerate(data['motion_refs']):
                with Path(ref['path']).open('rb') as stream:
                    r=session.post(base+'/upload/image',files={'image':(job+'-'+str(i)+'.png',stream)},data={'type':'input'},timeout=60)
                r.raise_for_status();value=r.json();uploaded.append('/'.join(filter(None,(value.get('subfolder'),value['name']))))
            graph=build_graph(h3.WORKFLOWS,data['compiled_prompt'],uploaded,manifest,tag,data['settings']['strength'],data['seed'],'video/fugue-motion/'+job)
            if camera:graph=camera_graph(data,manifest,manifest_path.parent/'trajectory.jsonl',uploaded[0],'video/fugue-camera/'+job)
            (folder/'submitted-graph.json').write_text(json.dumps(graph));h3.validate_h3_graph_nodes(session,base,graph)
            with h3._progress_connection(base,job) as connection:
                r=session.post(base+'/prompt',json={'prompt':graph,'client_id':job},timeout=60)
                if not r.ok:raise RuntimeError('控制工作流校验失败：'+r.text[:1600])
                info=h3._wait_for_video(session,base,r.json()['prompt_id'],connection,graph,progress)
            with session.get(base+'/view',params=info,stream=True,timeout=(10,120)) as response:
                response.raise_for_status()
                with (folder/'model-output.mp4').open('wb') as out:
                    for chunk in response.iter_content(1024*1024):h3.check_image_cancelled();out.write(chunk)
        # The model uses 17k+5 frames. Only tail padding is removed, never time-warp.
        subprocess.run(['ffmpeg','-y','-loglevel','error','-i',str(folder/'model-output.mp4'),'-vf',(f"setpts=PTS*{manifest['duration']*16/81},fps=24,tpad=stop_mode=clone:stop_duration=1," if camera else '')+f"crop={manifest['output_width']}:{manifest['output_height']}:(iw-ow)/2:(ih-oh)/2",'-frames:v',str(manifest['output_frames']),'-r','24','-c:v','libx264','-crf','16','-threads','2','-pix_fmt','yuv420p','-map','0:v:0','-map','0:a?','-c:a','aac','-t',str(manifest['duration']),'-movflags','+faststart',str(folder/'video.mp4')],check=True,timeout=120)
        (folder/'control-manifest.json').write_text(json.dumps(manifest));print(json.dumps({'stage':'成片已导出','percent':99}),flush=True)
    finally:
        h3.subprocess.Popen=original_popen
        shutil.rmtree(destination,ignore_errors=True)

if __name__=='__main__':main()
