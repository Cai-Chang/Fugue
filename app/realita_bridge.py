"""One isolated LightX2V process per accepted Realita task; no shell prompts."""
import json,os,sys,math,subprocess,wave
from pathlib import Path

def aligned_frames(seconds):
    frames=round(seconds*24)
    return frames+(5-frames%17)%17

def main():
    request=Path(sys.argv[1]).resolve();data=json.loads(request.read_text());cfg=json.loads(Path(sys.argv[2]).read_text());folder=request.parent
    mode=data['mode']
    if mode=='tts':
        subprocess.run([cfg['tts_python'],str(Path(__file__).with_name('avatar_tts.py')),str(request),str(Path(sys.argv[2]).resolve()),str(folder/'tts.wav')],check=True)
        subprocess.run(['ffmpeg','-nostdin','-v','error','-y','-i',str(folder/'tts.wav'),'-ac','1','-ar','24000',str(folder/'audio.wav')],check=True)
        with wave.open(str(folder/'audio.wav')) as w:data['duration']=w.getnframes()/w.getframerate()
        (folder/'audio.wav').chmod(0o600)
    task='refa2v' if mode=='tts' else 'refa2av' if mode=='ref2va' else mode
    source=Path(cfg['source']);preset=source/f'configs/minimax_h3_causal/5090/{task}_fp8_1gpu.json'
    config=json.loads(preset.read_text());config.update(dit_original_ckpt=cfg['fp8_dit'],dit_quantized_ckpt=cfg['fp8_dit'],text_encoder_quantized_ckpt=cfg['fp8_text'],video_vae_quantized_ckpt=cfg['fp8_vae'],adaln_cache_dir=str(Path(cfg['cache'])/'adaln'),use_compile=False,vae_use_compile=False,use_adaln_cache=True,text_encoder_quant_scheme='fp8-f16-accum',attn_type='torch_sdpa',vae_attn_type='torch_sdpa')
    from PIL import Image
    if data.get('width') and data.get('height'):width,height=data['width'],data['height']
    else:
        from realita_geometry import output_geometry
        with Image.open(folder/'portrait.png') as im:width,height,_=output_geometry(data.get('ratio','16:9'),im.size)
    config['reference_image_resize_mode']='match'
    config['request_defaults']={'num_frames':aligned_frames(data['duration']),'size':[height,width]}
    config['loop_audio']=False
    if mode in ('ref2va','refa2av'):config['reuse_input_audio']=False
    config_file=folder/'realita-config.json';config_file.write_text(json.dumps(config))
    frames=config['request_defaults']['num_frames'];prompt=data.get('scene_prompt',data.get('prompt',''))
    prompt+='\nThe exact same person as the reference image: preserve facial structure, body proportions, hairstyle, clothing, pose and scene. Keep the original framing, minimal body movement, no camera movement.'
    motion=data['motion']
    if mode in ('refa2av','ref2va'):
        voice=data.get('voice_description','自然清晰的普通话声音') if mode=='ref2va' else 'matching the provided reference voice'
        prompt+='\nThe person in the reference speaks naturally in the original pose. Voice: '+voice+' No background music.'
        motion+=' The person speaks with '+voice+': <d>[Chinese] '+data['speech']+'</d>'
    motions=json.dumps([{'frame':0,'text':motion}],ensure_ascii=False)
    env={**os.environ,'CUDA_VISIBLE_DEVICES':str(cfg.get('gpu','1')),'DTYPE':'BF16','SENSITIVE_LAYER_DTYPE':'BF16','HF_HOME':str(Path(cfg['cache'])/'huggingface'),'TORCH_HOME':str(Path(cfg['cache'])/'torch'),'TORCHINDUCTOR_CACHE_DIR':str(Path(cfg['cache'])/'inductor'),'TRITON_CACHE_DIR':str(Path(cfg['cache'])/'triton'),'PYTHONPATH':str(source)+os.pathsep+os.environ.get('PYTHONPATH','')}
    args=[cfg['python'],'-m','lightx2v.infer','--model_cls','minimax_h3_causal','--task',task,'--model_path',cfg['model'],'--config_json',str(config_file),'--prompt',prompt,'--image_path',str(folder/'portrait.png'),'--motions',motions,'--seed',str(data['seed']),'--num_frames',str(frames),'--size',str(height),str(width),'--save_result_path',str(folder/'video.mp4')]
    args=args[:1]+[str(Path(__file__).with_name('realita_lightx_entry.py'))]+args[3:]
    env['FUGUE_REALITA_REF2VA']='1' if mode=='ref2va' else '0'
    if mode!='ref2va':args+=['--audio_path',str(folder/'audio.wav')]
    os.chdir(source);os.execve(cfg['python'],args,env)

if __name__=='__main__':main()
