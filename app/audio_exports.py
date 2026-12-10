"""Cached MP3 derivatives; preserve original audio and enforce access in routes."""
import asyncio,os,shutil,subprocess,threading,time,uuid
from pathlib import Path
from weakref import WeakValueDictionary
from fastapi import HTTPException

_locks=WeakValueDictionary()
_conversion_slots=threading.BoundedSemaphore(2)

def encode_mp3(source,target):
    binary=os.environ.get('FFMPEG_BINARY') or shutil.which('ffmpeg')
    if not binary:raise HTTPException(503,'MP3转换暂不可用，请先下载原始WAV；服务器需安装FFmpeg')
    temporary=target.with_name('.'+target.stem+'.'+uuid.uuid4().hex+'.tmp.mp3')
    try:
        with _conversion_slots:
            subprocess.run([binary,'-nostdin','-hide_banner','-loglevel','error','-y','-i',str(source),
                            '-map','0:a:0','-vn','-c:a','libmp3lame','-b:a','256k','-threads','2',str(temporary)],
                           stdin=subprocess.DEVNULL,capture_output=True,check=True,timeout=180)
        if temporary.stat().st_size<100:raise RuntimeError('MP3输出为空')
        os.replace(temporary,target)
    except (subprocess.SubprocessError,OSError) as exc:
        raise HTTPException(503,'MP3转换失败，可继续下载原始WAV，请稍后重试') from exc
    finally:temporary.unlink(missing_ok=True)

async def ensure_mp3(source_id):
    from .main import ROOT,db,identifier
    key=(asyncio.get_running_loop(),source_id)
    lock=_locks.get(key)
    if lock is None:lock=asyncio.Lock();_locks[key]=lock
    async with lock:
        from .asset_center import require_available
        with db() as con:
            require_available(con,'music',source_id)
            source=con.execute('SELECT * FROM assets WHERE id=?',(source_id,)).fetchone()
            cached=con.execute("SELECT a.* FROM asset_derivatives d JOIN assets a ON a.id=d.asset_id WHERE d.source_id=? AND d.format='mp3'",(source_id,)).fetchone()
        if not source or not Path(source['path']).is_file():raise HTTPException(404,'原始音频不存在')
        path=Path(source['path'])
        if path.suffix.lower()=='.mp3':return dict(source)
        if path.suffix.lower()!='.wav':raise HTTPException(422,'此资源不是可转换的WAV音频')
        if cached and Path(cached['path']).is_file() and Path(cached['path']).stat().st_size>=100:return dict(cached)
        folder=ROOT/'assets/exports';folder.mkdir(parents=True,exist_ok=True)
        target=folder/(source_id+'.mp3')
        # Only a successfully encoded file is atomically renamed to this path.
        if not target.exists() or target.stat().st_size<100:await asyncio.to_thread(encode_mp3,path,target)
        name=Path(source['name']).stem+'.mp3'
        with db() as con:
            con.execute('BEGIN IMMEDIATE')
            try:require_available(con,'music',source_id)
            except HTTPException:
                target.unlink(missing_ok=True)
                raise
            mapping=con.execute("SELECT asset_id FROM asset_derivatives WHERE source_id=? AND format='mp3'",(source_id,)).fetchone()
            if mapping:
                aid=mapping['asset_id'];con.execute('UPDATE assets SET path=?,name=? WHERE id=?',(str(target),name,aid))
            else:
                aid=identifier();con.execute('INSERT INTO assets VALUES(?,?,?,?,?,?)',(aid,source['project_id'],name,str(target),'audio',time.time()))
                con.execute('INSERT INTO asset_derivatives VALUES(?,?,?)',(source_id,'mp3',aid))
            con.execute("INSERT OR REPLACE INTO job_assets SELECT id,?,'mp3' FROM jobs WHERE asset_id=?",(aid,source_id))
            return dict(con.execute('SELECT * FROM assets WHERE id=?',(aid,)).fetchone())
