"""Opt-in, local subprocess engine. ACE-Step remains the default."""
import asyncio,json,os,sys,time
from pathlib import Path
PROJECT=Path(__file__).resolve().parents[1]

def settings(root):
    p=root/'yue2-settings.json'
    return json.loads(p.read_text()) if p.exists() else {'enabled':False,'usage_mode':'unconfigured'}

def capability(root):
    config=settings(root);model=PROJECT/'models/yue2';python=PROJECT/'.venv-yue2/bin/python'
    installed=all(p.is_file() for p in [python,model/'verified-manifest.json',model/'YuE2-3B/model.safetensors',model/'YuE2-Vae/model.safetensors',model/'runtime-ready.json'])
    allowed=config.get('usage_mode') in ('noncommercial-research','commercial-authorized')
    enabled=bool(config.get('enabled'))
    return {'enabled':enabled,'installed':installed,'ready':installed and enabled and allowed,'usage_mode':config.get('usage_mode'),
            'reason':'已停用，可随时使用 ACE-Step' if not enabled else '模型或独立依赖尚未安装完成' if not installed else '请先配置研究用途或商业授权' if not allowed else '研究测试就绪；生成结果需试听',
            'max_score_seconds':600,'gpu':1}

def require_ready(root):
    c=capability(root)
    if not c['ready']:raise ValueError('YuE2 不可用：'+c['reason'])

async def execute(job):
    from .main import ROOT,db,update_job,asset_record,dump
    from .yue2_score import inspect_abc
    from .yue2_request import PURE_MODES,native_request
    data=json.loads(job['input']);jid=job['id'];require_ready(ROOT)
    pure=data['yue2_mode'] in PURE_MODES
    if not pure:inspect_abc(data['abc'],data['yue2_mode'])
    folder=ROOT/'assets'/jid;folder.mkdir(exist_ok=True);request=folder/'yue2-request.json'
    if (folder/'started.json').exists() and not (folder/'completed.json').exists():raise RuntimeError('上次 YuE2 生成被中断，未自动重复生成；请人工重试')
    if not (folder/'completed.json').exists():
        payload=native_request(data,jid)
        if not pure:payload['_score_seconds']=data['score_inspection']['seconds']
        request.write_text(dump(payload),encoding='utf-8')
        (folder/'started.json').write_text(dump({'started':time.time(),'retry_policy':'no automatic regeneration'}))
        update_job(jid,stage='YuE2 加载独立模型，准备'+('纯歌词生成' if pure else '按谱生成'))
        env={**os.environ,'CUDA_VISIBLE_DEVICES':'1','PYTHONPATH':str(PROJECT/'vendor/YuE2/src'),
             'HF_HUB_OFFLINE':'1','TRANSFORMERS_OFFLINE':'1','HF_HOME':str(PROJECT/'cache/yue2'),'PYTHONUNBUFFERED':'1'}
        log=(folder/'generation.log').open('ab')
        proc=await asyncio.create_subprocess_exec(str(PROJECT/'.venv-yue2/bin/python'),str(PROJECT/'deploy/yue2_worker.py'),'--request',str(request),'--output',str(folder),env=env,stdin=asyncio.subprocess.DEVNULL,stdout=log,stderr=log)
        try:
            began=time.monotonic()
            while proc.returncode is None:
                await asyncio.sleep(1)
                with db() as con:cancel=con.execute('SELECT cancel FROM jobs WHERE id=?',(jid,)).fetchone()['cancel']
                if cancel or not capability(ROOT)['ready']:
                    proc.terminate();await proc.wait();raise RuntimeError('YuE2 任务已取消或引擎已停用')
                if time.monotonic()-began>3600:
                    proc.kill();await proc.wait();raise TimeoutError('YuE2 生成超时，已释放 GPU')
                progress=folder/'progress.json'
                if progress.exists():
                    try:update_job(jid,stage=json.loads(progress.read_text())['stage'])
                    except (ValueError,KeyError):pass
            if proc.returncode:
                failure=folder/'failure.json'
                reason=json.loads(failure.read_text()).get('error','') if failure.exists() else ''
                raise RuntimeError('YuE2 生成失败：'+(reason or '请查看任务日志；没有改用其他模型'))
        finally:
            if proc.returncode is None:
                proc.kill();await proc.wait()
            log.close()
    complete=json.loads((folder/'completed.json').read_text())
    with db() as con:cancel=con.execute('SELECT cancel FROM jobs WHERE id=?',(jid,)).fetchone()['cancel']
    if cancel:raise RuntimeError('已取消，不发布生成结果')
    outputs=[('mix',folder/'YuE2_歌曲.wav'),('report',folder/'completed.json'),('request',request)]
    for path in [folder/'input.abc',folder/'generated.abc']:
        if path.exists():outputs.append(('abc',path))
    primary=None
    for role,path in outputs:
        name=(data.get('title')+'.wav') if role=='mix' and data.get('title') else path.name
        aid=asset_record(job['project_id'],path,name,'audio' if path.suffix=='.wav' else 'project')
        with db() as con:con.execute('INSERT OR REPLACE INTO job_assets VALUES(?,?,?)',(jid,aid,role))
        if role=='mix':primary=aid
    stage='YuE2 音频已生成，待试听；检测到生成被截断，不能作为完整歌曲' if any(complete['truncated'].values()) else 'YuE2 已生成，待人工检查唱词、旋律和自然度'
    update_job(jid,state='needs_review',stage=stage,asset_id=primary)
    from .audio_exports import ensure_mp3
    from .main import LOG
    try:await ensure_mp3(primary)
    except Exception:LOG.warning('MP3 export unavailable for asset %s; original WAV retained',primary,exc_info=True)
