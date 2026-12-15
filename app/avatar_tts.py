"""Local CPU speech synthesis; model and voice are administrator-controlled."""
import json,sys,wave
from pathlib import Path

def main():
    data=json.loads(Path(sys.argv[1]).read_text());cfg=json.loads(Path(sys.argv[2]).read_text());out=Path(sys.argv[3])
    from piper.voice import PiperVoice
    from piper.config import SynthesisConfig
    voice=cfg['tts_voices'][data['voice']]
    model=PiperVoice.load(voice['model'],config_path=voice['config'],use_cuda=False)
    with wave.open(str(out),'wb') as w:model.synthesize_wav(data['speech'],w,syn_config=SynthesisConfig(length_scale=1/data['rate']))
    with wave.open(str(out)) as w:duration=w.getnframes()/w.getframerate()
    if not 1<=duration<=120:
        out.unlink(missing_ok=True)
        raise RuntimeError('配音时长超过1—120秒范围，请调整台词或语速；未截断台词')
    out.chmod(0o600)
    print(json.dumps({'stage':'本地配音完成，正在准备数字人视频','audio_duration':duration}),flush=True)

if __name__=='__main__':main()
