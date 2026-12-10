"""Opt-in account community for completed media; recipes never expose private paths."""
import asyncio,json,os,secrets,shutil,subprocess,time,uuid
from pathlib import Path
from typing import Literal
from fastapi import APIRouter,Depends,HTTPException,Query
from fastapi.responses import FileResponse
from pydantic import BaseModel,Field
from . import accounts

def initialize(db):
    with db() as con:
        con.executescript('''CREATE TABLE IF NOT EXISTS gallery_posts(
        id TEXT PRIMARY KEY,user_id TEXT NOT NULL,job_id TEXT NOT NULL,title TEXT NOT NULL,
        caption TEXT NOT NULL,kind TEXT NOT NULL,recipe TEXT NOT NULL,media_path TEXT NOT NULL,
        poster_path TEXT,created REAL NOT NULL,UNIQUE(user_id,job_id));
        CREATE INDEX IF NOT EXISTS gallery_created ON gallery_posts(created DESC);
        CREATE INDEX IF NOT EXISTS gallery_owner ON gallery_posts(user_id,created DESC);''')

class Publish(BaseModel):
    job_id:str=Field(pattern=r'^[a-f0-9]{32}$')
    title:str=Field(min_length=1,max_length=80)
    caption:str=Field(default='',max_length=500)
    acknowledged:Literal[True]

def recipe(value):
    # Explicit public allowlist: no reference IDs, input files, paths or worker metadata.
    result={k:value.get(k) for k in ['kind','model','prompt','ratio','resolution','duration','seed','width','height']}
    result['kind']=value.get('kind','video');result['seed']=value.get('seed',42)
    result['reference_count']=len(value.get('references',[]))
    result['reference_tags']=[r['tag'] for r in value.get('references',[]) if isinstance(r.get('tag'),str)]
    return result

def router_for(root,db,require_session):
    router=APIRouter(prefix='/api/v1/gallery',dependencies=[Depends(require_session)])
    def uid():return accounts.current_user.get()['id']
    def find(pid,con):
        row=con.execute('SELECT p.*,u.username FROM gallery_posts p JOIN users u ON u.id=p.user_id WHERE p.id=?',(pid,)).fetchone()
        if not row or not Path(row['media_path']).is_file():raise HTTPException(404,'作品已撤回或不可用')
        return row
    def public(row):
        return {'id':row['id'],'title':row['title'],'caption':row['caption'],'kind':row['kind'],
                'author':row['username'],'mine':row['user_id']==uid(),'created':row['created'],'recipe':json.loads(row['recipe']),
                'url':'/api/v1/gallery/posts/'+row['id']+'/media','poster':'/api/v1/gallery/posts/'+row['id']+'/poster' if row['poster_path'] else None}
    @router.get('/posts')
    def listing(kind:Literal['all','image','video']='all',mine:bool=False,q:str=Query('',max_length=100),offset:int=Query(0,ge=0),limit:int=Query(24,ge=1,le=48)):
        with db() as con:
            where="(instr(lower(p.title||' '||p.caption||' '||json_extract(p.recipe,'$.prompt')),lower(?))>0)";params=[q.strip()]
            if mine:where+=' AND p.user_id=?';params.append(uid())
            counts={'all':0,'image':0,'video':0}
            for row in con.execute('SELECT p.kind,COUNT(*) AS n FROM gallery_posts p WHERE '+where+' GROUP BY p.kind',params):counts[row['kind']]=row['n'];counts['all']+=row['n']
            if kind!='all':where+=' AND p.kind=?';params.append(kind)
            rows=con.execute('SELECT p.*,u.username FROM gallery_posts p JOIN users u ON u.id=p.user_id WHERE '+where+' ORDER BY p.created DESC,p.id DESC LIMIT ? OFFSET ?',(*params,limit,offset)).fetchall()
            return {'items':[public(r) for r in rows],'total':counts[kind],'counts':counts,'offset':offset,'limit':limit}
    @router.get('/posts/{pid}')
    def detail(pid:str):
        with db() as con:return public(find(pid,con))
    @router.get('/posts/{pid}/recipe')
    def get_recipe(pid:str):
        with db() as con:return {'recipe':json.loads(find(pid,con)['recipe']),'references_included':False}
    @router.get('/posts/{pid}/media')
    def media(pid:str):
        with db() as con:row=find(pid,con)
        return FileResponse(row['media_path'],media_type='image/png' if row['kind']=='image' else 'video/mp4',headers={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'})
    @router.get('/posts/{pid}/poster')
    def poster(pid:str):
        with db() as con:row=find(pid,con)
        if not row['poster_path'] or not Path(row['poster_path']).is_file():raise HTTPException(404,'暂无封面')
        return FileResponse(row['poster_path'],media_type='image/png' if row['kind']=='image' else 'image/jpeg',headers={'Cache-Control':'private, no-store'})
    @router.post('/posts',status_code=201)
    async def publish(body:Publish):
        from .asset_center import require_available
        title=body.title.strip()
        if not title:raise HTTPException(422,'请填写作品名称')
        with db() as con:
            require_available(con,'generated',body.job_id)
            existing=con.execute('SELECT p.*,u.username FROM gallery_posts p JOIN users u ON u.id=p.user_id WHERE p.user_id=? AND p.job_id=?',(uid(),body.job_id)).fetchone()
            if existing:return public(existing)
            job=con.execute("SELECT * FROM video_jobs WHERE id=? AND user_id=? AND state='succeeded'",(body.job_id,uid())).fetchone()
            if not job or not job['output'] or not Path(job['output']).is_file():raise HTTPException(404,'只能发布自己的已完成图片或视频')
            value=json.loads(job['input']);kind=value.get('kind','video')
            if kind not in ('image','video'):raise HTTPException(422,'仅支持图片和视频作品')
        pid=uuid.uuid4().hex;folder=root/'gallery'/pid;folder.mkdir(parents=True,mode=0o700);output=folder/('image.png' if kind=='image' else 'video.mp4');poster_path=None
        try:
            await asyncio.to_thread(shutil.copyfile,job['output'],output);output.chmod(0o600)
            if kind=='image':poster_path=output
            else:
                original=Path(job['output']).with_name('poster.jpg');target=folder/'poster.jpg'
                if original.is_file():await asyncio.to_thread(shutil.copyfile,original,target);poster_path=target
                elif binary:=shutil.which(os.environ.get('FFMPEG_BINARY','ffmpeg')):
                    try:
                        result=await asyncio.to_thread(subprocess.run,[binary,'-nostdin','-v','error','-y','-i',str(output),'-frames:v','1','-vf','scale=640:-2',str(target)],capture_output=True,timeout=25)
                        if result.returncode==0 and target.is_file():poster_path=target
                    except (OSError,subprocess.TimeoutExpired):pass
                if poster_path:poster_path.chmod(0o600)
            with db() as con:
                con.execute('BEGIN IMMEDIATE')
                require_available(con,'generated',body.job_id)
                existing=con.execute('SELECT p.*,u.username FROM gallery_posts p JOIN users u ON u.id=p.user_id WHERE p.user_id=? AND p.job_id=?',(uid(),body.job_id)).fetchone()
                if existing:
                    for f in folder.iterdir():f.unlink()
                    folder.rmdir();return public(existing)
                con.execute('INSERT INTO gallery_posts VALUES(?,?,?,?,?,?,?,?,?,?)',(pid,uid(),body.job_id,title,body.caption.strip(),kind,json.dumps(recipe(value),ensure_ascii=False),str(output),str(poster_path) if poster_path else None,time.time()))
                return public(find(pid,con))
        except BaseException:
            for f in folder.iterdir():f.unlink(missing_ok=True)
            folder.rmdir();raise
    @router.delete('/posts/{pid}')
    def withdraw(pid:str):
        with db() as con:
            row=con.execute('SELECT * FROM gallery_posts WHERE id=? AND user_id=?',(pid,uid())).fetchone()
            if not row:raise HTTPException(404,'作品不存在或无权撤回')
            con.execute('DELETE FROM gallery_posts WHERE id=? AND user_id=?',(pid,uid()))
        # Only generated public copies are removed; the original job and output remain.
        folder=(root/'gallery'/pid).resolve()
        if folder.is_relative_to((root/'gallery').resolve()):
            for f in folder.glob('*'):
                try:f.unlink()
                except OSError:pass
            try:folder.rmdir()
            except OSError:pass
        return {'ok':True}
    return router
