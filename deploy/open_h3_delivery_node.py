"""Private fixed-graph helpers; never exposed through the platform's API."""
import json,subprocess,sys
from pathlib import Path
import numpy as np
import torch
import nodes

class FugueH3Draft:
    @classmethod
    def INPUT_TYPES(cls):return {'required':{'path':('STRING',)}}
    RETURN_TYPES=('IMAGE',);FUNCTION='load';CATEGORY='Fugue/private'
    def load(self,path):
        p=Path(path).resolve();root=Path('/data/bld/ai-music/data/video/jobs').resolve()
        if not p.is_relative_to(root) or p.name!='draft-768p.mp4':raise ValueError('Invalid private draft')
        info=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(p)]))
        v=next(x for x in info['streams'] if x['codec_type']=='video');w,h=int(v['width']),int(v['height'])
        raw=subprocess.check_output(['ffmpeg','-v','error','-i',str(p),'-vf','fps=24','-t','16','-f','rawvideo','-pix_fmt','rgb24','-'])
        images=np.frombuffer(raw,np.uint8).reshape(-1,h,w,3).copy()
        return (torch.from_numpy(images).float().div_(255),)

class FugueH3Upscale:
    @classmethod
    def INPUT_TYPES(cls):return {'required':{'latent':('LATENT',),'model_name':('STRING',),'width':('INT',),'height':('INT',)}}
    RETURN_TYPES=('LATENT',);FUNCTION='upscale';CATEGORY='Fugue/private'
    def upscale(self,latent,model_name,width,height):
        cls=nodes.NODE_CLASS_MAPPINGS['OpenH3RegenUpscale'];module=sys.modules[cls.__module__]
        key=f'fugue-{width}x{height}';module.RESOLUTION_NAMES[key]=key
        module.core.RESOLUTIONS[key]=(max(width,height),min(width,height),min(width,height))
        return (cls().upscale(latent,model_name,key,'bf16',True)[0],)

class FugueH3Sparse:
    @classmethod
    def INPUT_TYPES(cls):return {'required':{'model':('MODEL',)}}
    RETURN_TYPES=('MODEL',);FUNCTION='patch';CATEGORY='Fugue/private'
    def patch(self,model):
        out=nodes.NODE_CLASS_MAPPINGS['BlockSparseAttention'].execute(model,{'selection':'sol-attn','tau':1.0},0.0,1.0,min_tokens=12288,extra_tokens=256,sink_conditioning='exact_kv_and_rows',verbose=True)
        return out.result if hasattr(out,'result') else out.args

NODE_CLASS_MAPPINGS={'FugueH3Draft':FugueH3Draft,'FugueH3Upscale':FugueH3Upscale,'FugueH3Sparse':FugueH3Sparse}
