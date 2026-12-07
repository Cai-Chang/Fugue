"""Convert platform note events to the bounded native YuE2 two-voice ABC."""
import hashlib,importlib.util,json,math,re,sys
from functools import lru_cache
from pathlib import Path
from .score import validate_score
ROOT=Path(__file__).resolve().parents[1]
def section_label(name):
    name=str(name).lower()
    if '预副歌' in name or 'pre-chorus' in name:return 'pre-chorus'
    if '副歌' in name or 'chorus' in name:return 'chorus'
    if '桥' in name or 'bridge' in name:return 'bridge'
    if '尾' in name or 'outro' in name:return 'outro'
    if '前奏' in name or 'intro' in name:return 'intro'
    if '间奏' in name or 'interlude' in name:return 'interlude'
    return 'verse'
@lru_cache(maxsize=1)
def notation():
    p=ROOT/'vendor/YuE2/skills/yue2-music/scripts/abc_tools.py'
    spec=importlib.util.spec_from_file_location('bld_yue2_abc',p)
    if spec is None or spec.loader is None:raise ValueError('YuE2 曲谱校验组件尚未安装')
    module=importlib.util.module_from_spec(spec);sys.modules[spec.name]=module;spec.loader.exec_module(module);return module

def inspect_abc(text,mode='full'):
    if mode not in ('full','melody'):raise ValueError('请选择旋律或旋律与和弦模式')
    if not text.strip() or len(text)>100000:raise ValueError('请提供有效 ABC 曲谱（最多10万字符）')
    try:score=notation().parse_abc(text)
    except (ValueError,OSError) as e:raise ValueError('ABC 曲谱未通过校验：'+str(e)) from e
    if not score.voices['Vocal'].notes:raise ValueError('曲谱没有人声旋律音符')
    if mode=='melody' and any(v.chords for v in score.voices.values()):raise ValueError('旋律模式不接受和弦标记，请选择旋律与和弦模式或重新转换')
    seconds=float(score.voices['Vocal'].time)*60/score.bpm
    if seconds>600:raise ValueError(f'曲谱约{seconds:.1f}秒，超过600秒输入上限；不会静默截断')
    return {'seconds':round(seconds,3),'vocal_notes':len(score.voices['Vocal'].notes),'tempo':score.bpm,'sha256':hashlib.sha256(text.encode()).hexdigest(),'scope':'符号曲谱校验；不证明实际演唱遵谱或唱词正确'}

def _pitch(midi):
    if not 0<=midi<=127:raise ValueError('音高超出 MIDI 范围')
    names=['=C','^C','=D','^D','=E','=F','^F','=G','^G','=A','^A','=B'];s=names[midi%12];octave=midi//12-1
    if octave>=5:return s[:-1]+s[-1].lower()+"'"*(octave-5)
    return s+','*(4-octave)

def _duration(token,units,continued):
    pieces=[]
    while units:
        n=next(n for n in [48,32,24,16,12,8,6,4,3,2,1] if n<=units);units-=n
        pieces.append(token+str(n)+('-' if token!='z' and (units or continued) else ''))
    return ''.join(pieces)

def score_to_abc(score,mode='full'):
    validate_score(score)
    notes=sorted(score['notes'],key=lambda x:x['start_tick'])
    if not notes:raise ValueError('请先导入并校对曲谱，或直接粘贴 ABC 曲谱')
    if any(n['start_tick']%60 or n['duration_tick']%60 for n in notes):raise ValueError('当前转换支持三十二分音符网格；不会擅自量化或改变原谱时值')
    meter=score.get('meter',[4,4]);a,b=meter
    if not all(type(x) is int and x>0 for x in meter) or (480*4*a)%b:raise ValueError('不支持此拍号')
    bar=480*4*a//b
    if bar%60:raise ValueError('此拍号不在支持的时间网格上')
    tempo=score['bpm']
    if type(tempo) is not int:raise ValueError('当前 ABC 格式要求整数 BPM')
    key=re.fullmatch(r'([A-G][#b]?)(?:\s+(Major|Minor))?',score.get('key','C Major'),re.I)
    if not key:raise ValueError('请使用标准大调或小调调性')
    key=key.group(1)[0].upper()+key.group(1)[1:]+('m' if (key.group(2) or '').lower()=='minor' else '')
    chords={}
    if mode=='full':
        for c in score.get('chords',[]):
            symbol=c['symbol'];t=c['start_tick']
            if type(t) is not int or t<0 or t%60 or not notation().CHORD.fullmatch(symbol):raise ValueError('和弦格式或位置不受支持：'+str(c))
            if t in chords:raise ValueError('同一时刻存在多个和弦，请先校对')
            chords[t]=symbol
    end=math.ceil(max(n['start_tick']+n['duration_tick'] for n in notes)/bar)*bar
    if any(t>=end for t in chords):raise ValueError('和弦位于旋律结束之后，请先校对段落长度')
    sections={}
    for s in score.get('sections',[]):
        t=s.get('start_tick',0)
        if type(t) is not int or t%bar:raise ValueError('段落边界必须位于小节起点')
        label=section_label(s.get('name','verse'))
        sections[t]=label
    lines=['X:1','T:','M:'+str(a)+'/'+str(b),'L:1/32',f'Q:1/4={tempo}','V: Vocal clef=treble name="Vocal Melody" snm="Vocal"','V: Ins clef=treble name="Ins Melody" snm="Inst."','K:'+key]
    for start in range(0,end,bar):
        if start in sections:lines.append('% '+sections[start])
        bounds=sorted({start,start+bar}|{t for n in notes for t in [n['start_tick'],n['start_tick']+n['duration_tick']] if start<t<start+bar}|{t for t in chords if start<t<start+bar})
        tokens=[]
        for t,u in zip(bounds,bounds[1:]):
            n=next((n for n in notes if not n.get('vocal_rest') and n['start_tick']<=t<n['start_tick']+n['duration_tick']),None)
            if t in chords:tokens.append('"'+chords[t]+'"')
            tokens.append(_duration(_pitch(n['midi_pitch']) if n else 'z',(u-t)//60,n is not None and u<n['start_tick']+n['duration_tick']))
        lines+=['V: Vocal',''.join(tokens)+'|','V: Ins','Z|']
    abc='\n'.join(lines)+'\n';inspection=inspect_abc(abc,mode)
    parsed=notation().parse_abc(abc).voices['Vocal'].notes
    intended=[[n['start_tick']/480,n['midi_pitch'],n['duration_tick']/480] for n in notes if not n.get('vocal_rest')]
    assert [[float(t),p,float(d)] for t,p,d in parsed]==intended,'曲谱转换改变了旋律'
    return {'abc':abc,'inspection':inspection,'warnings':[i['message'] for i in score.get('issues',[])]+['请核对完整歌词与乐句是否匹配；转换保留音符，未强制建立模型的逐字对齐约束。'],'alignment':[{'note_id':n['id'],'lyric':n.get('lyric',''),'start_tick':n['start_tick'],'duration_tick':n['duration_tick'],'midi_pitch':n['midi_pitch']} for n in notes]}
