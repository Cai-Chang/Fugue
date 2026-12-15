"""PyTorch compatibility path for an unavailable SGL binary ABI.

Keep released FP8 weights/scales. Prefer PyTorch scaled GEMM; use BF16 tensor
cores on dequantized FP8 operands only if scaled GEMM is unsupported.
"""
def quantize_tokens(x):
    import torch
    scale=x.float().abs().amax(dim=-1,keepdim=True).clamp_min(1e-8)/448
    return (x.float()/scale).clamp(-448,448).to(torch.float8_e4m3fn),scale

def scaled_mm(a,b,scale_a,scale_b,out_dtype,bias=None):
    import torch
    sa=scale_a.float().reshape(-1,1);sb=scale_b.float().reshape(1,-1)
    try:return torch._scaled_mm(a,b,scale_a=sa,scale_b=sb,bias=bias,out_dtype=out_dtype)
    except (RuntimeError,NotImplementedError) as e:
        if 'out of memory' in str(e).lower():raise
        left=(a.float()*sa).to(out_dtype);right=(b.float()*sb).to(out_dtype)
        result=left@right
        return result if bias is None else result+bias

def install():
    from importlib import import_module
    sgl=import_module("lightx2v.common.ops.mm.sgl_kernel")
    if sgl.sgl_kernel is not None:return
    mm_weight=import_module("lightx2v.common.ops.mm.mm_weight")
    projection_group=import_module("lightx2v.common.ops.mm.projection_group")
    for module in (sgl,mm_weight,projection_group):
        module.sgl_fp8_per_token_quant=quantize_tokens
        module.sgl_fp8_scaled_mm=scaled_mm
    q_linear=import_module("lightx2v.models.input_encoders.hf.q_linear")
    q_linear.SglQuantLinearFp8.act_quant_func=lambda self,x:quantize_tokens(x)
    q_linear.sgl_fp8_scaled_mm=scaled_mm
    print('Realita: SGL binary unavailable; using PyTorch FP8 compatibility operators',flush=True)
