"""Build AdaLN tables from correctly dequantized released FP8 projections.

These are tables for the deployed FP8 model, not a claim to recover original
BF16 precision. No raw FP8 tensor is simply cast without its per-row scale.
"""
import os,sys,runpy
from pathlib import Path

def install_ref2va_cache_plan():
    """Image-only reference commit has no clean-audio timestep in its batch."""
    import torch
    from dataclasses import replace
    from lightx2v.models.networks.minimax_h3 import adaln_profiles,adaln_cache
    from lightx2v.models.networks.minimax_h3.packing import KEYFRAME_NOISE_AUG
    original=adaln_profiles.cache_plan
    def plan(config):
        value=original(config)
        if config['model_cls']!='minimax_h3_causal' or config['task']!='refa2av':
            raise ValueError('Ref2VA cache requires causal joint AV mode')
        times={**value.timesteps,'ref2va_reference':torch.tensor([KEYFRAME_NOISE_AUG],dtype=torch.float32)}
        return replace(value,cache_name='ref2va_'+value.cache_name,timesteps=times)
    adaln_profiles.cache_plan=plan
    adaln_cache.cache_plan=plan

def dequantize_rows(weight,scale,dtype):
    if weight.ndim!=2 or tuple(scale.shape)!=(weight.shape[0],1):
        raise ValueError('Expected released Realita per-row FP8 scales')
    return (weight.float()*scale.float()).to(dtype=dtype)

def install_reader(builder):
    import torch
    from safetensors import safe_open
    from lightx2v_platform.base.global_var import AI_DEVICE
    original=builder._CheckpointTensors.get
    def get(self,name,*,dtype=torch.bfloat16):
        if self.tensors is None and name.endswith('.weight'):
            path=self.locations[name]
            with safe_open(str(path),framework='pt',device='cpu') as f:
                if f.get_slice(name).get_dtype()=='F8_E4M3':
                    scale_name=name.removesuffix('.weight')+'.weight_scale'
                    if scale_name not in f.keys():raise ValueError('Missing FP8 scale: '+scale_name)
                    return dequantize_rows(f.get_tensor(name),f.get_tensor(scale_name),dtype).to(AI_DEVICE)
        return original(self,name,dtype=dtype)
    builder._CheckpointTensors.get=get

if __name__=='__main__':
    source=Path(os.environ.get('FUGUE_LIGHTX_ROOT','/data/bld/digital-human/src/LightX2V-main'))
    sys.path[:0]=[str(source),str(source/'tools/cache_minimax_h3_adaln')]
    sys.modules['deep_gemm']=None
    if os.environ.get('FUGUE_REALITA_REF2VA')=='1':install_ref2va_cache_plan()
    import builder
    install_reader(builder)
    runpy.run_path(str(source/'tools/cache_minimax_h3_adaln/cache_minimax_h3_adaln.py'),run_name='__main__')
