"""One isolated official YuE2 generation; preserve native artifacts."""
import argparse,json,os,sys,time,math
from pathlib import Path
root=Path(__file__).resolve().parents[1]
def main():
    p=argparse.ArgumentParser();p.add_argument('--request',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    request=json.loads(a.request.read_text());nominal=request.pop('_score_seconds',None);out=a.output
    pure=nominal is None
    def progress(stage,phase='loading',current=None,total=None):
        tmp=out/'progress.json.tmp';tmp.write_text(json.dumps({'stage':stage,'phase':phase,'current':current,'total':total,'time':time.time()},ensure_ascii=False));os.replace(tmp,out/'progress.json')
    progress('YuE2 校验模型，准备'+('纯歌词生成' if pure else '加载曲谱'))
    from yue2 import YuE2Pipeline
    pipe=YuE2Pipeline.from_pretrained(str(root/'models/yue2/YuE2-3B'),vae=str(root/'models/yue2/YuE2-Vae'),local_files_only=True,device='cuda',memory_budget_gib=32,backend='torch',progress=False)
    started=time.monotonic()
    def token(phase,value):
        token.count[phase]=token.count.get(phase,0)+1
        if token.count[phase]==1 or token.count[phase]%50==0:
            progress('YuE2 '+('自动作曲' if phase=='abc' else '生成歌曲')+('（纯歌词）' if pure else '（保留输入曲谱）'),phase,current=token.count[phase])
    token.count={}
    def steps(phase,done,total):
        progress(f'YuE2 {"合成声学细节" if phase=="nar" else "解码音频"} {done}/{total}',phase,done,total)
    try:
        # Official API permits semantic sampling overrides. For longer scores,
        # raise the default 9000-token cap rather than silently capping at 6min.
        max_tokens=12000 if pure else max(9000,math.ceil((nominal*1.35+30)*25)+1)
        options={'abc_sampling':{'max_tokens':8192}} if pure else {}
        if not pure:
            plan=pipe.plan(**request)
            if len(plan.prefix)+max_tokens+2>pipe.generation_config.context:raise ValueError('歌词与曲谱加上所需音频长度超过模型上下文容量；请按完整段落拆分')
        result=pipe(**request,**options,semantic_sampling={'max_tokens':max_tokens},on_token=token,on_progress=steps)
        progress('YuE2 保存音频与生成记录','saving')
        result.save_artifacts(out/'native');result.save(out/'YuE2_歌曲.wav')
        if 'abc' in request:(out/'input.abc').write_text(request['abc'],encoding='utf-8')
        elif result.abc is not None:(out/'generated.abc').write_text(result.abc,encoding='utf-8')
        report={'model':'m-a-p/YuE2-3B','decoder':'m-a-p/YuE2-Vae','truncated':result.truncated,'seconds':len(result.audio)/result.sample_rate,'sample_rate':result.sample_rate,'render_seconds':time.monotonic()-started,'human_acceptance':'pending','lyric_accuracy':'not verified','score_adherence':'not verified','postprocessing':'none; native model waveform saved','weights':result.weights}
        report.update(nominal_score_seconds=nominal,semantic_max_tokens=max_tokens)
        report.update(mode=request['cot'],external_abc='abc' in request,pure_lyrics=pure)
        (out/'completed.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');progress('YuE2 生成完成，等待试听','saving')
    except Exception as e:
        (out/'failure.json').write_text(json.dumps({'error':str(e)[:600],'type':type(e).__name__},ensure_ascii=False));raise
    finally:pipe.close()
if __name__=='__main__':main()
