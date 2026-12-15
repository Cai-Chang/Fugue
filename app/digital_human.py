"""Owned Realita inputs and serialized digital-human generation."""
import asyncio,json,os,signal,time,uuid
from pathlib import Path
from typing import Literal
from fastapi import APIRouter,Depends,File,HTTPException,UploadFile
from pydantic import BaseModel,Field,ConfigDict
from . import accounts

def config_path():return Path(os.environ.get('FUGUE_REALITA_CONFIG','/data/bld/digital-human/config.json'))
VOICES={'zh-huayan':'中文 · 华严','en-lessac':'English · Lessac'}

def progress_event(line):
    try:value=json.loads(line)
    except (ValueError,UnicodeDecodeError):return {}
    return value if isinstance(value,dict) else {}
def status():
    p=config_path();cfg=json.loads(p.read_text()) if p.is_file() else {}
    base=all(Path(cfg.get(k,'/nonexistent')).exists() for k in ('python','source','model','fp8_dit','fp8_text','fp8_vae')) and Path(cfg.get('validated_marker','/nonexistent')).is_file()
    tts=base and Path(cfg.get('tts_validated_marker','/nonexistent')).is_file()
    native=base and Path(cfg.get('native_validated_marker','/nonexistent')).is_file()
    flags={'refa2v':base,'refa2av':base,'tts':tts,'ref2va':native}
    capabilities=[{'mode':mode,'ready':ok,'requires_audio':mode in ('refa2v','refa2av'),'reason':'已就绪' if ok else '模型或该模式推理验收尚未完成'} for mode,ok in flags.items()]
    return {'ready':any(flags.values()),'reason':'离线成片服务已就绪' if base else '模型或推理环境尚未准备完成','modes':list(flags),'capabilities':capabilities,'voices':[{'id':k,'name':v} for k,v in VOICES.items()],'realtime':False}
def initialize(db):
    with db() as con:con.execute('CREATE TABLE IF NOT EXISTS avatar_audio(id TEXT PRIMARY KEY,user_id TEXT NOT NULL,name TEXT NOT NULL,path TEXT NOT NULL,duration REAL NOT NULL,created REAL NOT NULL)')
class Submit(BaseModel):
    model_config=ConfigDict(extra='forbid')
    mode:Literal['refa2v','refa2av','tts','ref2va']='refa2v'
    image_key:str=Field(pattern=r'^(upload|reference|generated):[a-f0-9]{32}$')
    audio_id:str|None=Field(default=None,pattern=r'^[a-f0-9]{32}$')
    voice:Literal['zh-huayan','en-lessac']='zh-huayan'
    rate:float=Field(default=1,ge=.7,le=1.4)
    voice_description:str=Field(default='自然、清晰、温暖的普通话声音。',max_length=500)
    prompt:str=Field(default='参考图中的同一人物自然讲话，保留原有脸型、体型、发型、服装、姿态和背景。',min_length=1,max_length=3000)
    speech:str=Field(default='',max_length=3000)
    motion:str=Field(default='自然讲话，轻微点头，表情生动，动作平稳。',min_length=1,max_length=1000)
    ratio:Literal['auto','16:9','9:16','1:1','4:3','3:4']='auto'
    duration:int=Field(default=10,ge=5,le=120)
    seed:int=Field(default=42,ge=0,le=2147483647)
def router_for(root,db,require_session):
    router=APIRouter(prefix='/api/v1/digital-human',dependencies=[Depends(require_session)])
    def uid():return accounts.current_user.get()['id']
    @router.get('/status')
    def ready():return status()
    @router.post('/audio',status_code=201)
    async def upload(file:UploadFile=File(...)):
        aid=uuid.uuid4().hex;folder=root/'digital-human'/'audio'/uid();folder.mkdir(parents=True,exist_ok=True)
        src=folder/(aid+'.input');dest=folder/(aid+'.wav');size=0
        try:
            with src.open('wb') as f:
                while chunk:=await file.read(1024*1024):
                    size+=len(chunk)
                    if size>50*1024*1024:raise HTTPException(413,'音频不能超过50MB')
                    f.write(chunk)
            process=await asyncio.create_subprocess_exec('ffmpeg','-nostdin','-v','error','-y','-i',str(src),'-t','121','-vn','-ac','1','-ar','24000',str(dest),stdout=asyncio.subprocess.DEVNULL,stderr=asyncio.subprocess.DEVNULL)
            try:await asyncio.wait_for(process.wait(),60)
            except asyncio.TimeoutError:process.kill();await process.wait();raise HTTPException(422,'音频解码超时')
            import wave
            if process.returncode or not dest.is_file():raise HTTPException(422,'无法解码音频，请上传 WAV、MP3 或 M4A')
            with wave.open(str(dest)) as w:duration=w.getnframes()/w.getframerate()
            if not 1<=duration<=120:raise HTTPException(422,'第一版支持1—120秒音频，请先截取样段')
            dest.chmod(0o600)
            with db() as con:con.execute('INSERT INTO avatar_audio VALUES(?,?,?,?,?,?)',(aid,uid(),(file.filename or 'audio')[:120],str(dest),duration,time.time()))
            return {'id':aid,'duration':duration}
        except BaseException:dest.unlink(missing_ok=True);raise
        finally:src.unlink(missing_ok=True);await file.close()
    @router.post('/jobs',status_code=202)
    def submit(body:Submit):
        service=status();cap=next((c for c in service.get('capabilities',[]) if c['mode']==body.mode),None)
        if not (cap['ready'] if cap else service['ready']):raise HTTPException(503,cap['reason'] if cap else service.get('reason','该模式尚未就绪'))
        if body.mode in ('refa2v','refa2av') and not body.audio_id:raise HTTPException(422,'当前模式需要上传驱动音频或参考声音')
        if body.mode in ('tts','ref2va') and body.audio_id:raise HTTPException(422,'无音频模式不接受参考音频，请清除音频输入')
        if body.mode!='refa2v' and not body.speech.strip():raise HTTPException(422,'请填写数字人要说的完整台词')
        with db() as con:
            con.execute('BEGIN IMMEDIATE')
            audio=None
            if body.audio_id:
                audio=con.execute('SELECT * FROM avatar_audio WHERE id=? AND user_id=?',(body.audio_id,uid())).fetchone()
                if not audio:raise HTTPException(404,'音频不存在或无权访问')
            from .asset_center import require_available
            source,aid=body.image_key.split(':');require_available(con,source,aid)
            if source=='upload':image=con.execute('SELECT path FROM studio_assets WHERE id=? AND user_id=?',(aid,uid())).fetchone()
            elif source=='reference':image=con.execute('SELECT path FROM video_assets WHERE id=? AND user_id=? AND id NOT IN(SELECT id FROM video_removed_assets)',(aid,uid())).fetchone()
            else:image=con.execute("SELECT output AS path FROM video_jobs WHERE id=? AND user_id=? AND state='succeeded' AND json_extract(input,'$.kind')='image'",(aid,uid())).fetchone()
            if not image or not Path(image['path']).is_file():raise HTTPException(404,'请选择当前账号可用的人物图片')
            from PIL import Image
            try:
                with Image.open(image['path']) as im:
                    from PIL import ImageOps
                    from .realita_geometry import output_geometry
                    width,height,ratio=output_geometry(body.ratio,ImageOps.exif_transpose(im).size)
                    im.load()
            except Exception:raise HTTPException(422,'人物参考必须是有效图片')
            if con.execute("SELECT 1 FROM video_jobs WHERE user_id=? AND state IN ('queued','running')",(uid(),)).fetchone():raise HTTPException(409,'已有生成任务在处理，请等待或取消')
            jid=uuid.uuid4().hex;folder=root/'video'/'jobs'/jid;folder.mkdir(parents=True,exist_ok=True)
            import shutil
            shutil.copyfile(image['path'],folder/'portrait.png');(folder/'portrait.png').chmod(0o600)
            if audio:
                shutil.copyfile(audio['path'],folder/'audio.wav');(folder/'audio.wav').chmod(0o600)
            duration=min(body.duration,audio['duration']) if body.mode=='refa2v' else body.duration
            value=body.model_dump()|{'operation':'digital_human','kind':'video','model':'sensenova-realita','ratio':ratio,'width':width,'height':height,'resolution':str(min(width,height))+'P','duration':duration,'references':[],'scene_prompt':body.prompt,'prompt':body.speech if body.mode!='refa2v' else body.prompt}
            now=time.time();con.execute('INSERT INTO video_jobs(id,user_id,state,stage,input,created,updated) VALUES(?,?,?,?,?,?,?)',(jid,uid(),'queued','等待数字人生成',json.dumps(value,ensure_ascii=False),now,now))
            return {'id':jid}
    return router

async def execute(root,db,jid,data,update,registry):
    cfg=json.loads(config_path().read_text());folder=root/'video'/'jobs'/jid
    request=folder/'realita-request.json';request.write_text(json.dumps(data,ensure_ascii=False));request.chmod(0o600)
    process=await asyncio.create_subprocess_exec(cfg['python'],str(Path(__file__).with_name('realita_bridge.py')),str(request),str(config_path()),stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.STDOUT,start_new_session=True)
    registry[jid]=process;update(jid,stage='正在生成本地配音' if data['mode']=='tts' else '加载数字人模型，首次启动可能较慢',progress=1)
    async def consume():
        with (folder/'realita.log').open('wb') as log:
            while line:=await process.stdout.readline():
                log.write(line);log.flush()
                event=progress_event(line)
                if event.get('stage'):update(jid,stage=event['stage'])
                if event.get('audio_duration'):
                    with db() as con:
                        row=con.execute('SELECT input FROM video_jobs WHERE id=?',(jid,)).fetchone();value=json.loads(row[0]);value['duration']=event['audio_duration'];con.execute('UPDATE video_jobs SET input=? WHERE id=?',(json.dumps(value,ensure_ascii=False),jid))
    reader=asyncio.create_task(consume());started=time.monotonic()
    try:
        while process.returncode is None:
            with db() as con:canceled=con.execute('SELECT cancel FROM video_jobs WHERE id=?',(jid,)).fetchone()[0]
            if canceled or time.monotonic()-started>14400:
                os.killpg(process.pid,signal.SIGTERM)
                try:await asyncio.wait_for(process.wait(),15)
                except asyncio.TimeoutError:os.killpg(process.pid,signal.SIGKILL);await process.wait()
                if canceled:update(jid,state='canceled',stage='已取消');return
                raise RuntimeError('数字人生成超时，请检查推理服务日志')
            await asyncio.sleep(.5)
        await reader
        with db() as con:canceled=con.execute('SELECT cancel FROM video_jobs WHERE id=?',(jid,)).fetchone()[0]
        if canceled:update(jid,state='canceled',stage='已取消');return
        if process.returncode:raise RuntimeError('Realita 推理失败，请检查该任务 realita.log')
        output=folder/'video.mp4'
        if not output.is_file() or output.stat().st_size<100:raise RuntimeError('未返回有效数字人视频')
        update(jid,state='succeeded',stage='数字人生成完成',progress=100,output=str(output))
    finally:
        if process.returncode is None:
            os.killpg(process.pid,signal.SIGKILL);await process.wait()
        await reader;registry.pop(jid,None)
