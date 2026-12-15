"""Process-local Ref2VA adapter: joint AV generation with image-only conditioning.

No silence audio, synthetic voice, or reference waveform is passed in this mode.
The LightX2V source remains unchanged. RefA2AV's AV sampler is reused with the
voice-reference validation/conditioning omitted, matching Realita's Ref2VA task.
"""
def install_ref2va():
    from realita_fp8_cache import install_ref2va_cache_plan
    install_ref2va_cache_plan()
    from lightx2v.models.runners.minimax_h3_causal.minimax_h3_causal_runner import MiniMaxH3CausalRunner
    from lightx2v.models.runners.minimax_h3_causal.motion import prepare_motions
    def encode(self):
        return encode_image_only(self,prepare_motions)
    MiniMaxH3CausalRunner._run_input_encoder_local_h3=encode


def encode_image_only(self,prepare_motions):
    if not self.generate_audio:raise RuntimeError('Ref2VA requires joint audio-video denoising')
    self.clear_conditioning_state();self._resolve_request_geometry();info=self.input_info
    if info.audio_path:raise RuntimeError('Ref2VA must not receive any audio input')
    if not info.image_path or not info.prompt.strip():raise RuntimeError('Ref2VA requires image and global text')
    self.motion_by_chunk=prepare_motions(info.motions,prompt=info.prompt,num_frames=self.request_num_frames)
    self.prepared_references=self._prepare_references({'image':info.image_path})
    if any(r.kind=='audio' for r in self.prepared_references):raise RuntimeError('Unexpected audio conditioning in Ref2VA')
    encoder=self.text_encoders[0]
    text=encoder.infer(info.prompt,references=self.prepared_references)
    motion=encoder.infer(self.motion_by_chunk[0])
    self.condition_video_latents,self.condition_audio_latents=self._encode_references(self.prepared_references)
    return {'text_encoder_output':text,'motion_text_output':motion}

if __name__=='__main__':
    import os,sys
    # The selected FP8 kernels do not use DeepGEMM; it needs nvcc even at import.
    if os.environ.get('FUGUE_REALITA_DISABLE_DEEP_GEMM','1')=='1':sys.modules['deep_gemm']=None
    from realita_kernels import install
    install()
    if os.environ.get('FUGUE_REALITA_REF2VA')=='1':install_ref2va()
    from lightx2v.infer import main
    main()
