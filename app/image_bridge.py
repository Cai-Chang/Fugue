"""Isolated image execution using installed runtimes and their normal license gate."""
import json,os,sys
from pathlib import Path

def h3_graph(prompt,paths,width,height,seed):
    graph={
        'model':{'class_type':'UNETLoader','inputs':{'unet_name':'minimax_h3_image_bf16_pdd6.safetensors','weight_dtype':'default'}},
        'clip':{'class_type':'CLIPLoader','inputs':{'clip_name':'qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors','type':'minimax','device':'default'}},
        'vae':{'class_type':'VAELoader','inputs':{'vae_name':'minimax_h3_image_vae_fp32.safetensors'}},
        'condition':{'class_type':'MiniMaxH3ImageConditioning','inputs':{'clip':['clip',0],'vae':['vae',0],'prompt':prompt,'width':width,'height':height,'images':{f'image_{i}':['ref'+str(i),0] for i in range(1,len(paths)+1)}}},
        'negative':{'class_type':'ConditioningZeroOut','inputs':{'conditioning':['condition',0]}},
        'sample':{'class_type':'KSampler','inputs':{'model':['model',0],'seed':seed,'steps':6,'cfg':1.0,'sampler_name':'lcm','scheduler':'simple','positive':['condition',0],'negative':['negative',0],'latent_image':['condition',1],'denoise':1.0}},
        'decode':{'class_type':'VAEDecode','inputs':{'samples':['sample',0],'vae':['vae',0]}}
    }
    for i,path in enumerate(paths,1):graph['ref'+str(i)]={'class_type':'LoadImage','inputs':{'image':path}}
    return graph

def main():
    request=json.loads(Path(sys.argv[1]).read_text());config=json.loads(Path(os.environ['FUGUE_IMAGE_CONFIG']).read_text())
    backend=Path(config['backend']);sys.path.insert(0,str(backend));os.chdir(backend);os.environ.update(config.get('environment',{}))
    from license_policy import require_license
    require_license('model',provider='local-qwen-image' if request.get('model')=='qwen-image' else 'local-minimax-h3-image')
    if request.get('check'):
        assert (Path(config['comfy_root'])/'comfy_extras/nodes_minimax_h3.py').is_file()
        assert all(Path(config[key]).is_dir() for key in ['qwen_model_dir','qwen_edit_model_dir'])
        print(json.dumps({'ready':True,'models':['qwen-image','minimax-h3-image']}),flush=True);return
    def progress(stage,percent,*args):print(json.dumps({'stage':stage,'percent':percent}),flush=True)
    from models.image_cancellation import ImageCancellation,cancellation_scope
    from models.local_media_scheduler import local_media_gpu_lease
    import signal
    token=ImageCancellation()
    def stop(*args):token.cancel();raise InterruptedError('图片生成已取消')
    signal.signal(signal.SIGTERM,stop)
    # One shared lease covers the isolated runner and its request-scoped service.
    with cancellation_scope(token),local_media_gpu_lease('image:'+request['engine']):
        token.check();progress('loading_model',1)
        if request['model']=='qwen-image':
            from models.image_client import ImageClient
            from models.local_qwen_image import release_qwen_image_resources
            from models.local_qwen_image_edit import release_qwen_image_edit_resources
            try:
                outputs=ImageClient().generate_image(prompt=request['prompt'],image_paths=request['references'],model=request['engine'],save_dir=str(Path(request['output']).parent),session_id='fugue-image',video_ratio=request['ratio'],resolution=f"{request['width']}X{request['height']}",seed=request['seed'],progress_callback=progress,cancel_token=token)
                from PIL import Image
                with Image.open(outputs[0]) as image:image.convert('RGB').save(request['output'],'PNG')
            finally:
                # Dedicated Fugue endpoints only; never stop a shared app worker.
                release_qwen_image_resources(stop_server=True)
                release_qwen_image_edit_resources(stop_server=True)
        else:
            run_h3(config,request,progress,token)
    print(json.dumps({'done':True}),flush=True)

def run_h3(config,request,progress,token):
    import subprocess,time
    # Wait for sufficient physical memory instead of terminating another model.
    while True:
        token.check()
        result=subprocess.run(['nvidia-smi','--query-gpu=index,memory.free','--format=csv,noheader,nounits'],capture_output=True,text=True,check=True)
        free={index.strip():int(value.strip()) for index,value in (line.split(',',1) for line in result.stdout.splitlines())}
        device=max(free,key=free.get)
        if free[device]>=config.get('h3_min_free_mib',83000):break
        progress('waiting_gpu',1);time.sleep(2)
    os.environ['CUDA_VISIBLE_DEVICES']=device
    comfy=Path(config['comfy_root']);sys.path.insert(0,str(comfy));os.chdir(comfy)
    # Comfy arguments must not see our JSON request path.
    sys.argv=[sys.argv[0],'--disable-all-custom-nodes','--disable-dynamic-vram','--cache-none']
    import asyncio,torch,nodes,folder_paths
    asyncio.run(nodes.init_extra_nodes(init_custom_nodes=False))
    # LoadImage intentionally rejects arbitrary absolute paths. Give this
    # isolated process its own input folder and copy only the bound assets.
    import shutil
    inputs=Path(request['output']).parent/'inputs';inputs.mkdir(exist_ok=True)
    folder_paths.set_input_directory(str(inputs));names=[]
    for i,source in enumerate(request['references'],1):
        name='reference_'+str(i)+'.png';target=inputs/name;shutil.copyfile(source,target);target.chmod(0o600);names.append(name)
    graph=h3_graph(request['prompt'],names,request['width'],request['height'],request['seed']);cache={}
    def run(key):
        if key in cache:return cache[key]
        token.check();entry=graph[key]
        def resolve(value):
            if isinstance(value,list) and len(value)==2 and isinstance(value[0],str) and value[0] in graph:return run(value[0])[value[1]]
            if isinstance(value,dict):return {k:resolve(v) for k,v in value.items()}
            return value
        inputs={name:resolve(value) for name,value in entry['inputs'].items()}
        if entry['class_type']=='KSampler':progress('sampling',20)
        if entry['class_type']=='VAEDecode':progress('decoding',90)
        cls=nodes.NODE_CLASS_MAPPINGS[entry['class_type']];instance=cls();result=getattr(instance,cls.FUNCTION)(**inputs)
        result=result.result if hasattr(result,'result') else result['result'] if isinstance(result,dict) else result
        cache[key]=result;return result
    with torch.inference_mode():
        image=run('decode')[0][0].detach().float().cpu().clamp(0,1).numpy()
        from PIL import Image
        import numpy as np
        Image.fromarray((image*255).round().astype(np.uint8)).save(request['output'],'PNG')

if __name__=='__main__':main()
