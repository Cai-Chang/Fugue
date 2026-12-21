"""Durable, account-scoped creative runs on the existing serial video worker."""
import json
import logging
import shutil
import os
import time
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field

from . import accounts, asset_center, resource_provenance, video_backend
from .agent_plan import Brief, Plan, Spec, check, compose, dependencies, graph, reference, steps

def token():
    return uuid.uuid4().hex

def dump(value):
    return json.dumps(value,ensure_ascii=False)

def initialize(db):
    with db() as con:
        con.executescript('''CREATE TABLE IF NOT EXISTS creative_plans(
            id TEXT PRIMARY KEY,user_id TEXT NOT NULL,version INTEGER NOT NULL,
            plan TEXT NOT NULL,history TEXT NOT NULL,source TEXT NOT NULL,
            analysis TEXT NOT NULL,state TEXT NOT NULL,jobs TEXT NOT NULL,
            pending TEXT NOT NULL,error TEXT NOT NULL,updated REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS creative_owner ON creative_plans(user_id,updated);
            CREATE INDEX IF NOT EXISTS creative_active ON creative_plans(state);''')

def fetch(con,uid,pid):
    row = con.execute('SELECT * FROM creative_plans WHERE id=? AND user_id=?',(pid,uid)).fetchone()
    if not row:
        raise HTTPException(404,'方案不存在')
    return row

def job(con,uid,jid):
    return con.execute('SELECT * FROM video_jobs WHERE id=? AND user_id=?',(jid,uid)).fetchone()

def usable(con,r):
    return bool(r and r['state']=='succeeded' and r['output'] and
                asset_center.available(con,'generated',r['id']) and Path(r['output']).is_file())

def show(con,row):
    p = Plan.model_validate_json(row['plan'])
    jobs = json.loads(row['jobs'])
    result = []
    for key,label in steps(p).items():
        r = job(con,row['user_id'],jobs.get(key))
        item = dict(key=key,label=label,state='waiting',progress=0)
        if r:
            item.update({k:r[k] for k in ('id','state','stage','progress','error')})
            if usable(con,r):
                item['url'] = '/api/v1/video/jobs/'+r['id']+'/output'
            elif r['state']=='succeeded':
                item.update(state='removed',stage='资产不可用')
        result.append(item)
    return {k:row[k] for k in ('id','version','source','analysis','state','error')} | dict(
        plan=p.model_dump(),history=json.loads(row['history']),steps=result)

def music_path(con,uid,key):
    if key in ('auto','off'):
        return None
    r=con.execute("""SELECT a.path FROM assets a JOIN project_owners o ON a.project_id=o.project_id
        WHERE o.user_id=? AND a.id=? AND a.kind='audio'""",(uid,key)).fetchone()
    if not r or not asset_center.available(con,'music',key) or not Path(r['path']).is_file():
        raise HTTPException(404,'配乐不可用，请更换')
    return r['path']

def media_request(root,con,uid,p,key,jobs):
    paths=[]
    for parent in dependencies(p,key):
        r=job(con,uid,jobs.get(parent))
        if not usable(con,r):
            raise HTTPException(409,'依赖的素材已移除，请恢复或重新生成')
        paths.append(r['output'])
    if key in ('detail','finish'):
        detail=key=='detail'
        return dict(operation='agent_finish',kind='image' if detail else 'video',model='fugue-edit',
                    prompt=p.title+' · '+steps(p)[key],ratio='1:3' if detail else p.ratio,
                    resolution='1080P' if detail else p.resolution,references=[],seed=p.seed,
                    duration=0 if detail else sum(s.duration for s in p.shots),inputs=paths,
                    music_file=None if detail else music_path(con,uid,p.music),
                    music=p.music,voice=p.voice,captions=p.captions,shots=[s.model_dump() for s in p.shots])
    image=key.startswith('image')
    i=int(key[-1])
    ref=p.reference
    if ref:
        reference(con,uid,ref)
    elif paths:
        # Independent snapshot so deleting the original cannot break an accepted job.
        original=Path(paths[0])
        ref=token()
        folder=root/'video'/'references'/uid
        folder.mkdir(parents=True,exist_ok=True)
        snapshot=folder/(ref+'.png')
        try:
            os.link(original,snapshot)
        except OSError:
            shutil.copyfile(original,snapshot)
        con.execute('INSERT INTO video_assets VALUES(?,?,?,?,?)',(ref,uid,p.title,str(snapshot),time.time()))
        resource_provenance.mark(con,ref,uid,'generated:'+jobs['image0'])
    text=p.images[i] if image else p.shots[i].prompt
    prompt=('以@图1作为参考图，保持主体外观一致。' if ref else '')+'。'.join([p.subject,p.style,text])
    if not image and p.voice=='off' and p.shots[i].dialogue:
        prompt+='\n台词或旁白：'+p.shots[i].dialogue
    shop=p.mode=='commerce'
    req=video_backend.VideoRequest(prompt=prompt,kind='image' if image else 'video',
        commerce=(['main','poster','scene'][i] if image else 'ad') if shop else None,
        model='minimax-h3-image' if image else 'minimax-h3-int8',
        ratio='1:1' if shop and image else p.ratio,resolution='1080P' if image else p.resolution,
        duration=5 if image else p.shots[i].duration,seed=p.seed,
        references=[dict(asset_id=ref,tag='图1')] if ref else [])
    return video_backend.prepare(req,lambda aid:reference(con,uid,aid))

def advance(root,con,row):
    uid,pid=row['user_id'],row['id']
    p=Plan.model_validate_json(row['plan'])
    jobs=json.loads(row['jobs'])
    pending=json.loads(row['pending'])
    state,error='running',''
    while pending:
        key=pending[0]
        r=job(con,uid,jobs.get(key))
        if r and r['state'] in ('queued','running'):
            return
        if usable(con,r):
            pending.pop(0)
            continue
        if r:
            state='canceled' if r['state']=='canceled' else 'failed'
            error=steps(p)[key]+' · '+(r['error'] or ('已取消' if state=='canceled' else '请检查素材并重试'))
            break
        if con.execute("SELECT 1 FROM video_jobs WHERE user_id=? AND state IN ('queued','running')",(uid,)).fetchone():
            return
        value=media_request(root,con,uid,p,key,jobs)
        jid=token()
        now=time.time()
        con.execute("""INSERT INTO video_jobs(id,user_id,state,stage,input,created,updated)
                     VALUES(?,?,'queued',?,?,?,?)""",(jid,uid,'等待生成 · '+steps(p)[key],dump(value),now,now))
        jobs[key]=jid
        break
    else:
        state='succeeded' if all(usable(con,job(con,uid,jobs.get(k))) for k in steps(p)) else 'partial'
    con.execute('UPDATE creative_plans SET jobs=?,pending=?,state=?,error=?,updated=? WHERE id=?',
                (dump(jobs),dump(pending),state,error,time.time(),pid))

def tick(root,db):
    with db() as con:
        active=con.execute("SELECT id FROM creative_plans WHERE state='running' ORDER BY updated").fetchall()
    for item in active:
        try:
            with db() as con:
                con.execute('BEGIN IMMEDIATE')
                row=con.execute("SELECT * FROM creative_plans WHERE id=? AND state='running'",(item['id'],)).fetchone()
                if row:
                    advance(root,con,row)
        except Exception as exc:
            msg=exc.detail if isinstance(exc,HTTPException) else '准备素材失败，请检查输入后重试'
            if not isinstance(exc,HTTPException):
                logging.exception('creative step failed')
            with db() as con:
                con.execute("UPDATE creative_plans SET state='failed',error=? WHERE id=? AND state='running'",(msg,item['id']))

class Revision(Spec):
    version: int = Field(ge=1)

class Edit(Revision):
    plan: Plan

class Run(Revision):
    target: str = Field(default='all',max_length=16)

def invalidate(p,jobs,changed):
    for k in steps(p):
        if k in changed or changed.intersection(dependencies(p,k)):
            changed.add(k)
            jobs.pop(k,None)

def writable(row,body):
    if row['version']!=body.version or row['state']=='running':
        raise HTTPException(409,'方案正在执行或已更新，请重新打开')

def router_for(root,db,require_session):
    router=APIRouter(prefix='/api/v1/agent',dependencies=[Depends(require_session)])
    def uid():
        return accounts.current_user.get()['id']

    @router.get('/plans')
    def listing():
        with db() as con:
            return [dict(r) for r in con.execute("""SELECT id,state,updated,json_extract(plan,'$.title') AS title
                FROM creative_plans WHERE user_id=? ORDER BY updated DESC LIMIT 80""",(uid(),))]

    @router.post('/plans')
    async def create(b:Brief):
        user=uid()
        with db() as con:
            prev=fetch(con,user,b.previous) if b.previous else None
            path=reference(con,user,b.reference) if b.reference else None
            music_path(con,user,b.music)
        history=json.loads(prev['history'])[-7:] if prev else []
        prior=json.loads(prev['plan']) if prev else None
        if prior:
            prior={k:prior[k] for k in ('title','concept','style','subject','images','shots')}
        p,analysis,model=await compose(root,user,b,prior,path)
        history.append(dict(request=b.request,answer=p.concept))
        pid=token()
        with db() as con:
            con.execute('INSERT INTO creative_plans VALUES(?,?,1,?,?,?,?,?,?,?,?,?)',
                        (pid,user,p.model_dump_json(),dump(history),model,analysis,'draft','{}','[]','',time.time()))
            return show(con,fetch(con,user,pid))

    @router.get('/plans/{pid}')
    def read(pid:str):
        with db() as con:
            return show(con,fetch(con,uid(),pid))

    @router.put('/plans/{pid}')
    def edit(pid:str,body:Edit):
        with db() as con:
            con.execute('BEGIN IMMEDIATE')
            row=fetch(con,uid(),pid)
            writable(row,body)
            old=Plan.model_validate_json(row['plan'])
            p=check(body.plan)
            if p.mode!=old.mode:
                raise HTTPException(422,'切换任务类型请新建方案')
            if p.reference:
                reference(con,uid(),p.reference)
            music_path(con,uid(),p.music)
            jobs=json.loads(row['jobs'])
            changed=set(steps(old))-set(steps(p))
            if any(getattr(old,k)!=getattr(p,k) for k in ('style','subject','ratio','reference','seed')):
                jobs.clear()
            else:
                changed.update(f'image{i}' for i,img in enumerate(p.images) if old.images[i]!=img)
                for i,shot in enumerate(p.shots):
                    if i>=len(old.shots) or old.shots[i]!=shot or old.resolution!=p.resolution or (old.voice=='off')!=(p.voice=='off'):
                        changed.add(f'shot{i}')
                if old!=p:
                    changed.add('finish')
                invalidate(p,jobs,changed)
                jobs={k:v for k,v in jobs.items() if k in steps(p)}
            if old!=p:
                con.execute("""UPDATE creative_plans SET plan=?,jobs=?,version=version+1,state='draft',
                    pending='[]',error='',updated=? WHERE id=?""",(p.model_dump_json(),dump(jobs),time.time(),pid))
            return show(con,fetch(con,uid(),pid))

    @router.post('/plans/{pid}/run',status_code=202)
    def run(pid:str,body:Run):
        with db() as con:
            con.execute('BEGIN IMMEDIATE')
            row=fetch(con,uid(),pid)
            writable(row,body)
            if con.execute("SELECT 1 FROM creative_plans WHERE user_id=? AND state='running'",(uid(),)).fetchone():
                raise HTTPException(409,'已有方案正在执行，请完成或停止后再试')
            p=Plan.model_validate_json(row['plan'])
            jobs=json.loads(row['jobs'])
            if p.reference:
                reference(con,uid(),p.reference)
            if body.target!='all' and body.target not in steps(p):
                raise HTTPException(422,'未知的执行步骤')
            missing={k for k in steps(p) if not usable(con,job(con,uid(),jobs.get(k)))}
            if body.target!='all':
                missing.add(body.target)
            invalidate(p,jobs,missing)
            pending=[]
            def need(k):
                if k not in jobs and k not in pending:
                    for dep in dependencies(p,k):
                        need(dep)
                    pending.append(k)
            for k in steps(p) if body.target=='all' else [body.target]:
                need(k)
            if any(k.startswith('image') for k in pending) and not video_backend.image_backend.configured():
                raise HTTPException(503,'图片生成服务尚未配置')
            if any(k.startswith('shot') for k in pending) and not video_backend.configured():
                raise HTTPException(503,'视频生成服务尚未配置')
            if 'finish' in pending and p.voice!='off' and any(s.dialogue for s in p.shots):
                from .digital_human import config_path
                config=config_path()
                cfg=json.loads(config.read_text()) if config.is_file() else {}
                if not Path(cfg.get('tts_python','')).is_file() or p.voice not in cfg.get('tts_voices',{}):
                    raise HTTPException(503,'配音服务未配置，请切换为保留原声')
            if not pending:
                raise HTTPException(409,'已全部完成，可以选择单个步骤重做')
            con.execute("""UPDATE creative_plans SET state='running',pending=?,jobs=?,version=version+1,
                        error='',updated=? WHERE id=?""",(dump(pending),dump(jobs),time.time(),pid))
            advance(root,con,fetch(con,uid(),pid))
            return show(con,fetch(con,uid(),pid))

    @router.post('/plans/{pid}/cancel')
    def cancel(pid:str,body:Revision):
        with db() as con:
            con.execute('BEGIN IMMEDIATE')
            row=fetch(con,uid(),pid)
            if row['version']!=body.version or row['state']!='running':
                raise HTTPException(409,'执行状态已变化，请刷新')
            jobs=json.loads(row['jobs'])
            for jid in jobs.values():
                con.execute("""UPDATE video_jobs SET cancel=1,state=CASE WHEN state='queued' THEN 'canceled' ELSE state END,
                    stage='正在取消',updated=? WHERE id=? AND user_id=? AND state IN ('queued','running')""",(time.time(),jid,uid()))
            con.execute("UPDATE creative_plans SET state='canceled',version=version+1,pending='[]',updated=? WHERE id=?",(time.time(),pid))
            return show(con,fetch(con,uid(),pid))

    @router.post('/plans/{pid}/canvas')
    def canvas(pid:str,body:Revision):
        with db() as con:
            row=fetch(con,uid(),pid)
            if row['version']!=body.version:
                raise HTTPException(409,'请先刷新方案')
            p=Plan.model_validate_json(row['plan'])
            if p.reference:
                reference(con,uid(),p.reference)
            outputs={k:j for k,j in json.loads(row['jobs']).items() if usable(con,job(con,uid(),j))}
            doc=graph(p,outputs)
            cid=token()
            now=time.time()
            con.execute('INSERT INTO studio_canvases VALUES(?,?,?,?,?,?,?)',(cid,uid(),p.title,doc.model_dump_json(),0,now,now))
            return {'id':cid}
    return router
