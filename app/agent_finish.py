"""Local, cancelable postproduction. Only validated server-owned inputs enter this process."""
import asyncio
import json
import math
import os
import signal
import subprocess
import sys
import tempfile
import wave
from array import array
from pathlib import Path

def detail(inputs,out):
    from PIL import Image, ImageOps
    page=Image.new('RGB',(1080,3240),'white')
    for i,path in enumerate(inputs):
        with Image.open(path) as im:
            tile=ImageOps.contain(im.convert('RGB'),(1080,1080),Image.Resampling.LANCZOS)
            page.paste(tile,((1080-tile.width)//2,1080*i+(1080-tile.height)//2))
    page.save(out)

def score(path,seconds,seed):
    # A quiet four-chord bed with a soft attack, decaying arpeggios and a final fade.
    hz=24000
    notes=[(48,55,64,67),(45,52,60,64),(41,48,57,60),(43,50,59,62)]
    with wave.open(str(path),'wb') as w:
        w.setparams((1,2,hz,0,'NONE','NONE'))
        for beat in range(seconds*2):
            chord=notes[(beat//4+seed)%4]
            tones=[2*math.pi*440*2**((m-69)/12) for m in (chord[0],chord[beat%4]+12)]
            samples=array('h')
            for n in range(hz//2):
                t=n/hz
                envelope=min(1,t*60,(.5-t)*30,seconds-beat*.5-t)*math.exp(-4*t)
                samples.append(int(5100*envelope*(math.sin(t*tones[0])+math.sin(t*tones[1]))))
            if sys.byteorder!='little':
                samples.byteswap()
            w.writeframes(samples.tobytes())

def probe(path):
    return json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(path)]))

def stamp(t):
    return f'00:{t//60:02d}:{t%60:02d},000'

def render(data,out,tmp,config):
    def ff(*args):
        subprocess.run([os.environ.get('FFMPEG_BINARY','ffmpeg'),'-nostdin','-v','error','-y',*map(str,args)],check=True,cwd=tmp)
    cfg=json.loads(config.read_text()) if data['voice']!='off' else {}
    total=0
    subtitles=[]
    clips=[]
    for i,(path,shot) in enumerate(zip(data['inputs'],data['shots'],strict=True)):
        streams=probe(path)['streams']
        if not i:
            video=next(s for s in streams if s['codec_type']=='video')
            w,h=video['width'],video['height']
        sec=shot['duration']
        line=' '.join(shot['dialogue'].split())
        if line and data['captions']:
            import html
            subtitles.append(f'{len(subtitles)+1}\n{stamp(total)} --> {stamp(total+sec)}\n{html.escape(line)}\n\n')
        total+=sec
        args=['-i',path]
        audio='0:a:0'
        speed=1
        if data['voice']!='off' and line:
            request=tmp/'speech.json'
            request.write_text(json.dumps(dict(speech=line,voice=data['voice'],rate=1)))
            speech=tmp/'voice.wav'
            subprocess.run([cfg['tts_python'],str(Path(__file__).with_name('avatar_tts.py')),str(request),str(config),str(speech)],check=True)
            with wave.open(str(speech)) as reader:
                speed=max(1,reader.getnframes()/reader.getframerate()/(sec-.1))
            if speed>1.45:
                raise ValueError(f'镜头 {i+1} 旁白过长，请缩短文案或延长镜头')
            args+=['-i',speech]
            audio='1:a:0'
        elif not any(s['codec_type']=='audio' for s in streams):
            args+=['-f','lavfi','-i','anullsrc=r=48000:cl=stereo']
            audio='1:a:0'
        video_filter=(f'scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,'
                      'setsar=1,fps=24,setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration=15')
        ff(*args,'-map','0:v:0','-map',audio,'-vf',video_filter,'-af',
           f'aresample=48000,atempo={speed:.6f},apad,afade=t=out:st={sec-.12}:d=0.12',
           '-t',sec,'-ac',2,'-c:v','libx264','-threads',4,'-preset','fast','-crf',17,
           '-pix_fmt','yuv420p','-c:a','pcm_s16le',f'{i}.mkv')
        clips.append(f"file '{i}.mkv'\n")
        print(15+int(58*(i+1)/len(data['shots'])),flush=True)
    (tmp/'clips.txt').write_text(''.join(clips))
    inputs=['-f','concat','-safe','1','-i','clips.txt']
    maps=['-map','0:v']
    music=data['music']!='off'
    if music:
        track=data['music_file']
        if not track:
            track=tmp/'music.wav'
            score(track,total,data['seed'])
        inputs+=['-stream_loop','-1','-i',track]
        maps+=['-filter_complex',f'[1:a]volume=0.22,afade=t=out:st={total-1}:d=1[m];[0:a][m]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.94[a]','-map','[a]']
    else:
        maps+=['-map','0:a']
    if subtitles:
        (tmp/'captions.srt').write_text(''.join(subtitles),encoding='utf8')
        inputs+=['-f','srt','-i','captions.srt']
        maps+=['-map','2:s' if music else '1:s','-c:s','mov_text','-disposition:s:0','default']
    print(85,flush=True)
    ff(*inputs,*maps,'-t',total,'-c:v','copy','-c:a','aac','-b:a','192k','-movflags','+faststart',out)
    info=probe(out)
    types={s['codec_type'] for s in info['streams']}
    if abs(float(info['format']['duration'])-total)>.25 or not {'video','audio'}<=types or (subtitles and 'subtitle' not in types):
        raise ValueError('成片音轨、字幕或时长校验未通过')

async def execute(root,db,jid,data,update,processes):
    from .digital_human import config_path
    folder=(root/'video'/'jobs'/jid).resolve()
    proc=None
    def canceled():
        with db() as con:
            return con.execute('SELECT cancel FROM video_jobs WHERE id=?',(jid,)).fetchone()['cancel']
    try:
        folder.mkdir(mode=0o700,parents=True,exist_ok=True)
        out=folder/('image.png' if data['kind']=='image' else 'video.mp4')
        update(jid,stage='制作详情长图' if data['kind']=='image' else '剪辑与混音',progress=5)
        with tempfile.TemporaryDirectory(dir=folder) as work:
            request=Path(work)/'job.json'
            request.write_text(json.dumps(data))
            proc=await asyncio.create_subprocess_exec(sys.executable,__file__,str(request),str(out),str(config_path().resolve()),
                stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.STDOUT,start_new_session=True)
            processes[jid]=proc
            error='合成失败，请检查素材和配音配置'
            try:
                while True:
                    if canceled():
                        break
                    try:
                        line=await asyncio.wait_for(proc.stdout.readline(),1)
                    except asyncio.TimeoutError:
                        continue
                    if not line:
                        await proc.wait()
                        break
                    msg=line.decode(errors='replace').strip()
                    if msg.isdigit() and len(msg)<=2:
                        update(jid,progress=int(msg))
                    if msg.startswith('镜头 ') or msg.startswith('成片音轨'):
                        error=msg[:100]
            finally:
                if proc.returncode is None:
                    try:
                        os.killpg(proc.pid,signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    await proc.wait()
            if canceled():
                out.unlink(missing_ok=True)
                update(jid,state='canceled',stage='已取消')
            elif proc.returncode or not out.is_file():
                update(jid,state='failed',stage='合成失败',error=error)
            else:
                update(jid,state='succeeded',stage='合成完成',output=str(out),progress=100)
    except Exception:
        update(jid,state='failed',stage='合成失败',error='本地剪辑服务异常，请检查磁盘与依赖')
    finally:
        processes.pop(jid,None)

if __name__=='__main__':
    request,out,config=map(Path,sys.argv[1:])
    data=json.loads(request.read_text())
    if data['kind']=='image':
        detail(data['inputs'],out)
    else:
        try:
            render(data,out,request.parent,config)
        except ValueError as exc:
            print(str(exc),flush=True)
            sys.exit(1)
