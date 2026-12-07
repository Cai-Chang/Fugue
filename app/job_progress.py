"""Report actual per-stage progress; never infer a whole-song percentage."""
import json,math,re

COMPLETE={'succeeded','needs_review','accepted','rejected'}
TERMINAL=COMPLETE|{'failed','canceled','archived'}

def describe(job,root):
    state=job['state']
    if state in COMPLETE:return {'phase':'complete','determinate':True,'value':100,'detail':'音频生成完成'}
    if state in TERMINAL:return {'phase':state,'determinate':False,'value':None,'detail':'任务已结束'}
    if state=='queued':return {'phase':'queued','determinate':False,'value':None,'detail':'等待前面的任务完成'}
    data={}
    if job.get('type')=='generate_yue2':
        try:data=json.loads((root/'assets'/job['id']/'progress.json').read_text(encoding='utf-8'))
        except (OSError,ValueError):pass
        if not isinstance(data,dict):data={}
    current,total=data.get('current'),data.get('total')
    # Workers started by older releases only have a textual stage.
    if not data.get('phase'):
        stage=data.get('stage') or job.get('stage','')
        match=re.search(r'(合成声学细节|解码音频)\s+(\d+)/(\d+)',stage)
        if match:current,total=int(match[2]),int(match[3]);data['phase']='nar' if match[1]=='合成声学细节' else 'vae'
    if all(type(x) in (int,float) and math.isfinite(x) for x in [current,total]) and total>0 and 0<=current<=total:
        return {'phase':data.get('phase','running'),'determinate':True,'value':round(current/total*100,1),
                'stage':data.get('stage') or job.get('stage',''),
                'current':current,'total':total,'detail':f'当前阶段 {current:g} / {total:g}，非整首总进度'}
    phase=data.get('phase','running')
    detail={'loading':'正在加载模型','abc':'正在规划旋律，完成后进入音乐生成','semantic':'正在生成音乐，完成后进入音频合成',
            'saving':'正在保存音频和生成记录'}.get(phase,'正在处理，等待模型反馈')
    return {'phase':phase,'determinate':False,'value':None,'detail':detail,'stage':data.get('stage') or job.get('stage','')}
