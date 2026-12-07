"""Explicit phrase-final rests, with auditable in-bar timing changes only."""
import re
from copy import deepcopy
from .document_calibration import normalize_lyrics
from .score import validate_score


BREATH_PROMPT = ('Sing each lyric line as a complete musical phrase. Connected singing within words and phrases, '
                 'then release the final syllable and leave a clearly audible short breath before the next line. '
                 'Respect the notated vocal rests while the accompaniment continues. '
                 'Take a longer breath between verse, pre-chorus and chorus. Do not pause between individual syllables. ')


def add_phrase_breaths(score):
    """Read *lyric lines*, not Word layout blocks; never cut a note or lyric out.

    Borrow a half beat (one beat at a section change) from the last bar of
    each line. Compress only its contiguous tail on the 60-tick grid. This is
    an explicit performance interpretation, not lossless source timing.
    """
    validate_score(score)
    if score.get('phrase_breathing'):
        raise ValueError('此版本已安排句尾换气；请从未处理的版本重新调整，避免重复压缩')
    s=deepcopy(score);notes=sorted(s['notes'],key=lambda n:n['start_tick'])
    if not notes:raise ValueError('请先校准歌词与曲谱')
    if any(n['start_tick']%60 or n['duration_tick']%60 for n in notes):
        raise ValueError('换气处理要求音符位于三十二分音符网格，不会静默量化')
    if any(a['start_tick']+a['duration_tick']>b['start_tick'] for a,b in zip(notes,notes[1:])):
        raise ValueError('换气处理仅支持已校准的单声部旋律')
    expected=normalize_lyrics(s.get('lyrics',''))
    actual=''.join(n.get('lyric','') for n in notes if n.get('lyric') not in ('SP','AP','+','',None))
    if not expected or actual!=expected:raise ValueError('逐字配字与歌词不一致，请先从原Word校准')
    # Blank lyric slots are SP/AP in the importer. Keep their source notes
    # for audit, but make their vocal performance silent rather than humming.
    for n in notes:
        if n.get('lyric') in ('SP','AP'):n['vocal_rest']=True
    lines=[normalize_lyrics(x) for x in s['lyrics'].splitlines()]
    lines=[x for x in lines if x]
    cumulative=[];count=0
    for i,n in enumerate(notes):
        if n.get('lyric') not in ('SP','AP','+','',None):count+=len(n['lyric']);cumulative.append((count,i))
    ends={c:i for c,i in cumulative};bar=480*4*s.get('meter',[4,4])[0]//s.get('meter',[4,4])[1]
    section_ticks={x['start_tick'] for x in s.get('sections',[]) if x['start_tick']>0}
    report=[];offset=0;previous_end=-1
    for line in lines:
        offset+=len(line)
        if offset not in ends:raise ValueError('歌词行在多字音符内部结束，须先校对配字')
        last=ends[offset]
        while last+1<len(notes) and notes[last+1].get('lyric')=='+':last+=1
        end=notes[last]['start_tick']+notes[last]['duration_tick']
        next_sung=next((n for n in notes[last+1:] if not n.get('vocal_rest')),None)
        following=next_sung['start_tick'] if next_sung else s.get('duration_tick',end)
        if following<end:raise ValueError('乐句重叠，不能安排换气')
        target=480 if following in section_ticks else 240
        existing=following-end;required=max(0,target-existing)
        first=last;bar_start=(end-1)//bar*bar
        # Stop at existing rests, the lyric-line start, or the bar boundary.
        while first>previous_end+1 and notes[first-1]['start_tick']>=bar_start and notes[first-1]['start_tick']+notes[first-1]['duration_tick']==notes[first]['start_tick']:
            first-=1
        tail=notes[first:last+1];original=deepcopy(tail)
        available=sum(n['duration_tick']//60-1 for n in tail)
        take=min(required//60,available)
        units=[n['duration_tick']//60 for n in tail]
        for _ in range(take):
            j=max(range(len(units)),key=lambda j:(units[j],j));units[j]-=1
        cursor=tail[0]['start_tick']
        for n,u in zip(tail,units):n.update(start_tick=cursor,duration_tick=u*60);cursor+=u*60
        achieved=existing+take*60
        report.append({'text':line,'line_end_tick':following,'section_boundary':following in section_ticks,
                       'requested_rest_tick':target,'rest_tick':achieved,'rest_ms':round(achieved/480*60/s['bpm']*1000),
                       'status':'ready' if achieved>=target else 'limited_by_note_density',
                       'before':original,'after':deepcopy(tail)})
        previous_end=last
    s['notes']=notes
    assert [(n['id'],n['midi_pitch'],n.get('lyric')) for n in notes]==[(n['id'],n['midi_pitch'],n.get('lyric')) for n in sorted(score['notes'],key=lambda n:n['start_tick'])]
    s['phrase_breathing']={'policy':'lyric_line_final_rest_v1','lines':report,'source_timing_changed':True,
        'wordless_source_notes_as_vocal_rest':[n['id'] for n in notes if n.get('vocal_rest')],
        'notice':'保留全部歌词、音高顺序与小节总时长；句末所在小节的音符起止有所调整。模型是否执行休止需检查与试听。'}
    s.setdefault('warnings',[]).append(s['phrase_breathing']['notice'])
    validate_score(s)
    return s
