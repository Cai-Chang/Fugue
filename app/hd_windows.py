"""Bound the 2K time axis. Join only matching frames from the same native draft."""
import json
import subprocess
import tempfile
from pathlib import Path


def frame_count(path):
    result = subprocess.check_output([
        'ffprobe', '-v', 'error', '-select_streams', 'v:0',
        '-show_entries', 'stream=nb_frames,r_frame_rate', '-of', 'json', str(path)
    ], timeout=45)
    video = json.loads(result)['streams'][0]
    if video['r_frame_rate'] != '24/1':
        raise ValueError('高清原片帧率异常')
    return int(video['nb_frames'])


def transcode(*args):
    subprocess.run(['ffmpeg','-nostdin','-v','error','-y',*map(str,args)],
                   timeout=600,check=True)


def render_pair(request, render, report):
    """Two overlapping windows of at most 202 frames for current 15 s maximum."""
    target = Path(request['output'])
    draft = target.with_name('draft-768p.mp4')
    count = frame_count(draft)
    if not 241 <= count <= 384:
        raise ValueError('高清原片帧数超出分段范围')
    overlap = 20
    start = (count-overlap)//2
    with tempfile.TemporaryDirectory(dir=target.parent,prefix='hd-') as temp:
        parts = []
        for i,(lo,hi) in enumerate(((0,start+overlap),(start,count))):
            part = Path(temp)/str(i)
            part.mkdir()
            clip = part/'draft-768p.mp4'
            output = part/'video.mp4'
            def progress(stage,percent,*_,index=i):
                stage = 'regen_first' if index==0 else 'regen_second'
                report(stage,54+19*index+max(0,min(18,(percent-55)//2)))
            progress('',55)
            transcode('-i',draft,'-an','-vf',f'trim=start_frame={lo}:end_frame={hi},setpts=PTS-STARTPTS',
                      '-c:v','libx264','-preset','ultrafast','-crf','0',clip)
            try:
                render({**request,'output':str(output)},progress)
            finally:
                log=part/'open-h3-engine.log'
                if log.is_file():
                    log.replace(target.with_name(f'open-h3-part-{i+1}.log'))
            if frame_count(output)!=hi-lo:
                raise RuntimeError('高清片段帧数异常，已保留原片')
            parts.append(output)
        report('regen_encoding',94)
        # Both windows depict the same 20 source frames at the join. Never stretch time.
        graph = (f'[0:v][1:v]xfade=transition=fade:duration={overlap/24:.9f}:'
                 f'offset={start/24:.9f},format=yuv420p[v]')
        joined=Path(temp)/'joined.mp4'
        transcode('-filter_complex_threads','4','-i',parts[0],'-i',parts[1],'-i',draft,
                  '-filter_complex',graph,'-map','[v]','-map','2:a:0?','-c:a','copy',
                  '-c:v','libx264','-threads','8','-crf','15','-preset','fast','-movflags','+faststart',joined)
        if frame_count(joined)!=count:
            raise RuntimeError('合并前后帧数不符，已保留原片')
        joined.replace(target)
        target.with_name('open-h3-summary.json').write_text(json.dumps({
            'engine':'open-h3-regenerate','resolution':'2K','source':draft.name,
            'original_audio':True,'frames':count,'overlap':overlap,'windows':2
        }))
