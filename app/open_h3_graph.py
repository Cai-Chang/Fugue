"""Fixed Open-H3-Regenerate graph, preserving composition and original soundtrack."""
import json
from pathlib import Path
try:from .h3_resolution import dimensions,computed_size
except ImportError:from h3_resolution import dimensions,computed_size

def build_graph(workflows,request,prefix,resources):
    base=json.loads((Path(workflows)/'start_end.json').read_text());g={k:base[k] for k in ('model','clip','video_vae','audio_vae')}
    def add(k,typ,**inputs):g[k]={'class_type':typ,'inputs':inputs};return [k,0]
    w,h=dimensions(request['ratio'],request['resolution']);cw,ch=computed_size(request['ratio'],request['resolution'])
    images=add('draft','FugueH3Draft',path=request['draft'])
    prepared=add('prepare','OpenH3RegenPrepareDraft',images=images,size='keep (snap to 32)',max_frames=0,source_fps=24.0)
    latent=add('encode','VAEEncode',pixels=prepared,vae=['video_vae',0])
    up=add('upscale','FugueH3Upscale',latent=latent,model_name=resources['latent_upscaler'],width=cw,height=ch)
    av=add('av','OpenH3RegenRefineLatent',latent=up,audio_mode='silence (reference)',audio_vae=['audio_vae',0])
    model=add('refiner','OpenH3RegenLora',model=['model',0],lora_name=resources['lora'],curve_name=resources['curve'],curve_table=resources['curve_table'],strength=1.0,curve_strength=1.0,lora_dtype='bf16')
    condition=add('condition','MiniMaxH3ImageToVideo',clip=['clip',0],vae=['video_vae',0],prompt=request['prompt'],width=cw,height=ch,length=['av',1])
    sparse=add('sparse','FugueH3Sparse',model=model)
    guider=add('guider','BasicGuider',model=sparse,conditioning=condition)
    noise=add('noise','RandomNoise',noise_seed=request['seed'])
    sigmas=add('sigmas','OpenH3RegenSigmas',steps=3,start_sigma=0.8)
    sampler=add('sampler','KSamplerSelect',sampler_name='euler')
    sampled=add('sample','SamplerCustomAdvanced',noise=noise,guider=guider,sampler=sampler,sigmas=sigmas,latent_image=av)
    decoded=add('decode','OpenH3RegenFastVAEDecode',samples=sampled,vae_name=resources['fast_vae'],keep_loaded=False,vae=['video_vae',0])
    finished=add('finish','OpenH3RegenFinish',images=decoded,frame_count=['prepare',1],crop='none')
    cropped=add('crop','ImageCrop',image=finished,width=w,height=h,x=(cw-w)//2,y=(ch-h)//2)
    video=add('video','CreateVideo',images=cropped,fps=24.0)
    add('92','SaveVideo',video=video,filename_prefix=prefix,format='mp4',codec='h264')
    return g
