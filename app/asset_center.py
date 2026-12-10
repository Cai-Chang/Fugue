"""Owner-scoped generated assets with reversible trash and durable purge tombstones."""
import json,mimetypes,time
from pathlib import Path
from typing import Literal
from fastapi import APIRouter,Depends,HTTPException,Query
from fastapi.responses import FileResponse
from . import accounts

def initialize(db):
    with db() as con:
        con.execute('''CREATE TABLE IF NOT EXISTS asset_bin(
          source TEXT NOT NULL,asset_id TEXT NOT NULL,user_id TEXT NOT NULL,
          state TEXT NOT NULL,deleted REAL NOT NULL,PRIMARY KEY(source,asset_id))''')
        con.execute('CREATE INDEX IF NOT EXISTS asset_bin_owner ON asset_bin(user_id,state)')

def canonical(con,source,aid):
    if source=='music':
        row=con.execute('SELECT source_id FROM asset_derivatives WHERE asset_id=?',(aid,)).fetchone()
        if row:aid=row['source_id']
    return source,aid

def available(con,source,aid):
    source,aid=canonical(con,source,aid)
    return not con.execute('SELECT 1 FROM asset_bin WHERE source=? AND asset_id=?',(source,aid)).fetchone()

def require_available(con,source,aid):
    if not available(con,source,aid):raise HTTPException(404,'资产已移入回收站或永久删除')

def router_for(root,db,require_session):
    router=APIRouter(prefix='/api/v1/asset-center',dependencies=[Depends(require_session)])
    def uid():return accounts.current_user.get()['id']
    # Only generated files: imported references, source documents and MP3 cache copies are excluded.
    inventory="""SELECT 'generated' AS source,v.id,COALESCE(json_extract(v.input,'$.kind'),'video') AS kind,
      substr(json_extract(v.input,'$.prompt'),1,100) AS name,v.created,v.output AS path
      FROM video_jobs v WHERE v.user_id=? AND v.state='succeeded' AND v.output IS NOT NULL
      UNION ALL SELECT 'music',a.id,'music',a.name,a.created,a.path FROM assets a
      JOIN project_owners p ON p.project_id=a.project_id WHERE p.user_id=? AND a.kind='audio'
      AND a.id NOT IN (SELECT asset_id FROM asset_derivatives)
      AND (a.id IN (SELECT asset_id FROM jobs WHERE asset_id IS NOT NULL)
        OR a.id IN (SELECT asset_id FROM job_assets))"""
    def find(con,source,aid):
        if source not in ('music','generated'):raise HTTPException(404,'资产不存在')
        row=con.execute('SELECT * FROM ('+inventory+') WHERE source=? AND id=?',(uid(),uid(),source,aid)).fetchone()
        if not row:raise HTTPException(404,'资产不存在或无权访问')
        return dict(row)
    def safe(path):
        p=Path(path).resolve()
        if not p.is_relative_to(root.resolve()):raise HTTPException(409,'资产路径异常，未执行文件操作')
        return p
    def public(row):
        base=f"/api/v1/asset-center/{row['source']}/{row['id']}"
        path=safe(row['path']);present=path.is_file()
        return {k:row[k] for k in ('source','id','kind','name','created')}|{
          'key':row['source']+':'+row['id'],'deleted':row.get('deleted'),
          'available':present,'bytes':path.stat().st_size if present else 0,
          'url':base+'/content','download':base+'/content?download=true',
          'mp3':base+'/content?download=true&format=mp3' if row['kind']=='music' and path.suffix.lower() in ('.wav','.mp3') else None,
          'poster':base+'/poster' if row['kind']=='video' else base+'/content'}
    @router.get('')
    def listing(kind:Literal['all','music','image','video']='all',trash:bool=False,q:str=Query('',max_length=100),offset:int=Query(0,ge=0),limit:int=Query(24,ge=1,le=60)):
        with db() as con:
            sql='SELECT i.*,b.deleted FROM ('+inventory+") i LEFT JOIN asset_bin b ON b.source=i.source AND b.asset_id=i.id WHERE "+("b.state='trash'" if trash else 'b.state IS NULL')+" AND instr(lower(i.name),lower(?))>0"
            params=[uid(),uid(),q.strip()];counts={'all':0,'music':0,'video':0,'image':0}
            for r in con.execute('SELECT kind,COUNT(*) AS n FROM ('+sql+') GROUP BY kind',params):
                if r['kind'] in counts:counts[r['kind']]=r['n'];counts['all']+=r['n']
            if kind!='all':sql+=' AND i.kind=?';params.append(kind)
            rows=con.execute(sql+(' ORDER BY b.deleted DESC' if trash else ' ORDER BY i.created DESC')+',i.id DESC LIMIT ? OFFSET ?',(*params,limit,offset)).fetchall()
            return {'items':[public(dict(r)) for r in rows],'total':counts[kind],'counts':counts,'trash':trash}
    @router.get('/{source}/{aid}/content')
    async def content(source:str,aid:str,download:bool=False,format:Literal['original','mp3']='original'):
        with db() as con:row=find(con,source,aid);require_available(con,source,aid)
        path=safe(row['path']);name=row['name'] or '赋格作品'
        if not path.is_file():raise HTTPException(404,'资产文件不可用')
        if format=='mp3':
            if source!='music':raise HTTPException(422,'仅音乐支持MP3下载')
            from .audio_exports import ensure_mp3
            derivative=await ensure_mp3(aid);path=safe(derivative['path']);name=derivative['name']
        with db() as con:require_available(con,source,aid)
        filename=Path(name).stem[:100]+path.suffix
        return FileResponse(path,filename=filename if download else None,media_type=mimetypes.guess_type(path.name)[0],headers={'Cache-Control':'private, no-store'})
    @router.get('/{source}/{aid}/poster')
    def poster(source:str,aid:str):
        with db() as con:row=find(con,source,aid);require_available(con,source,aid)
        path=safe(row['path']).with_name('poster.jpg')
        if row['kind']!='video' or not path.is_file():raise HTTPException(404,'暂无封面')
        return FileResponse(path,media_type='image/jpeg',headers={'Cache-Control':'private, no-store'})
    @router.delete('/{source}/{aid}')
    def trash(source:str,aid:str):
        with db() as con:
            con.execute('BEGIN IMMEDIATE');find(con,source,aid)
            row=con.execute('SELECT state FROM asset_bin WHERE source=? AND asset_id=?',(source,aid)).fetchone()
            if row and row['state']=='purged':raise HTTPException(404,'资产已永久删除')
            con.execute('INSERT OR IGNORE INTO asset_bin VALUES(?,?,?,?,?)',(source,aid,uid(),'trash',time.time()))
        return {'ok':True,'recoverable':True}
    @router.post('/{source}/{aid}/restore')
    def restore(source:str,aid:str):
        with db() as con:
            con.execute('BEGIN IMMEDIATE');row=find(con,source,aid)
            item=con.execute("SELECT 1 FROM asset_bin WHERE source=? AND asset_id=? AND user_id=? AND state='trash'",(source,aid,uid())).fetchone()
            if not item:raise HTTPException(404,'回收站中没有此资产')
            if not safe(row['path']).is_file():raise HTTPException(409,'文件已不存在，无法恢复')
            con.execute('DELETE FROM asset_bin WHERE source=? AND asset_id=?',(source,aid))
        return {'ok':True}
    @router.delete('/{source}/{aid}/permanent')
    def purge(source:str,aid:str):
        with db() as con:
            con.execute('BEGIN IMMEDIATE');row=find(con,source,aid)
            item=con.execute("SELECT state FROM asset_bin WHERE source=? AND asset_id=? AND user_id=?",(source,aid,uid())).fetchone()
            if not item:raise HTTPException(409,'请先移入回收站')
            if item['state']=='purged':return {'ok':True,'permanent':True}
            # Running tasks may still read these files; never unlink their inputs mid-generation.
            busy=con.execute("SELECT 1 FROM video_jobs WHERE user_id=? AND state IN ('queued','running')",(uid(),)).fetchone()
            busy=busy or con.execute("SELECT 1 FROM jobs j JOIN project_owners p ON p.project_id=j.project_id WHERE p.user_id=? AND j.state IN ('queued','running')",(uid(),)).fetchone()
            if busy:raise HTTPException(409,'仍有生成任务在运行，请完成或取消后再永久删除')
            paths=[safe(row['path'])]
            if source=='music':
                paths.extend(safe(r['path']) for r in con.execute('SELECT a.path FROM assets a JOIN asset_derivatives d ON d.asset_id=a.id WHERE d.source_id=?',(aid,)))
            elif row['kind']=='video':paths.append(safe(row['path']).with_name('poster.jpg'))
            try:
                for p in paths:p.unlink(missing_ok=True)
            except OSError:raise HTTPException(503,'文件清理暂未完成，资产保留在回收站，请重试') from None
            con.execute("UPDATE asset_bin SET state='purged' WHERE source=? AND asset_id=?",(source,aid))
        return {'ok':True,'permanent':True}
    return router
