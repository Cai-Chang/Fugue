"""Lossless text-jianpu ingestion and explicitly audited syllable allocation.

The source pitch events and bar durations are immutable. When there are more
syllables than notes a note is subdivided at its original pitch. Fewer syllables
produce melismas, never invented or discarded words. This is an interpretation
of ambiguous notation and is always exposed in the import report.
"""
import re
from copy import deepcopy

PPQ=480
DEGREES=[0,2,4,5,7,9,11]
SECTION=re.compile(r'^(?:主歌|预副歌|副歌|桥段|尾副歌|尾奏|前奏|间奏|Verse|Chorus|Bridge|Outro|Intro)',re.I)
TOKEN=re.compile(r'([#b]?)([0-7])([,，\'’]*)(\.*)(?:/(2|4|8))?|([—–-])')

def spoken_text(text):
    # Decimal pronunciation is preserved in source_text and audited separately.
    def integer(value):
        chars='零一二三四五六七八九';n=int(value)
        if n<10:return chars[n]
        if value.startswith('0') or n>=10000:return ''.join(chars[int(x)] for x in value)
        result='';zero=False
        for unit,name in [(1000,'千'),(100,'百'),(10,'十'),(1,'')]:
            digit=n//unit;n%=unit
            if digit:
                if zero:result+='零';zero=False
                result+=('' if digit==1 and unit==10 and not result else chars[digit])+name
            elif result and n:zero=True
        return result
    def decimal(m):
        chars='零一二三四五六七八九'
        whole,frac=m.group().split('.')
        return integer(whole)+'点'+''.join(chars[int(x)] for x in frac)
    text=re.sub(r'\d+\.\d+',decimal,text)
    text=re.sub(r'\d+',lambda m:integer(m.group()),text)
    return ''.join(re.findall(r'[\u3400-\u9fff]',text))

def normalize_lyrics(text):
    return spoken_text(re.sub(r'\[[^\]]*\]','',text))

def allocate(notes,text,audit,bar,source_line):
    """Return monotonic subdivisions retaining every original pitch event."""
    notes=deepcopy(notes)
    chars=list(spoken_text(text))
    if not notes:
        if chars:raise ValueError(f'第 {bar} 小节含唱词但没有可演唱音符')
        return []
    if not chars:
        for n in notes:n['lyric']='SP'
        return notes
    source_count=len(notes)
    if len(chars)>source_count:
        counts=[1]*source_count
        for _ in range(len(chars)-source_count):
            # Split the longest remaining span, favoring later beats on ties.
            i=max(range(source_count),key=lambda i:(notes[i]['duration_tick']/counts[i],i))
            counts[i]+=1
        split=[]
        for note,count in zip(notes,counts):
            for i in range(count):
                n=deepcopy(note)
                if note['duration_tick']%60 or count>note['duration_tick']//60:
                    raise ValueError(f'第 {bar} 小节配字过密或时值超出当前三十二分音符网格，须人工校对')
                units=[note['duration_tick']//60]
                while len(units)<count:
                    j=max(range(len(units)),key=lambda j:(units[j],j))
                    length=units[j]
                    if length<2:raise ValueError('配字过密，不能无损拆分')
                    units[j:j+1]=[(length+1)//2,length//2]
                a=sum(units[:i])*60;b=a+units[i]*60
                n.update(start_tick=note['start_tick']+a,duration_tick=b-a)
                split.append(n)
        notes=split
    if len(chars)==len(notes):
        for n,char in zip(notes,chars):n['lyric']=char
    else:
        # Spread syllable onsets over the complete melodic phrase.
        onsets={int(i*len(notes)/len(chars)):char for i,char in enumerate(chars)}
        for i,n in enumerate(notes):n['lyric']=onsets.get(i,'+')
    if source_count!=len(chars):
        audit.append({'bar':bar,'source_line':source_line,'kind':'subdivision' if len(chars)>source_count else 'melisma',
                      'source_note_count':source_count,'syllable_count':len(chars),'text':text.strip(),
                      'message':f'{source_count} 个原音符对应 {len(chars)} 字；'+('同音拆分时值' if len(chars)>source_count else '连音延长元音')+'，保留原音高顺序和小节长度'})
    return notes

def parse_document(text):
    lines=[(i+1,x.strip()) for i,x in enumerate(text.splitlines()) if x.strip()]
    title=lines[0][1][:120] if lines else '导入歌曲'
    bpm_match=re.search(r'(?:BPM|速度)[：:\s]*(\d+)',text,re.I)
    bpm=int(bpm_match[1]) if bpm_match else 72
    if not 30<=bpm<=300:raise ValueError('BPM 须为 30 至 300')
    meter=re.search(r'拍号[：:\s]*(\d+)\s*/\s*(\d+)',text)
    if meter and meter.group(1,2)!=('4','4'):raise ValueError('当前文档按谱模式支持 4/4 拍，请转换曲谱后导入')
    if re.search(r'调性[：:\s]*[A-G][#b]?\s*(?:小调|minor)',text,re.I):raise ValueError('当前文本简谱导入支持大调，请提供明确的移调音符或 MIDI')
    key_match=re.search(r'(?:调性|1\s*=)[：:\s]*([A-G][#b]?)',text)
    key=key_match[1] if key_match else 'C'
    semitone={'C':0,'D':2,'E':4,'F':5,'G':7,'A':9,'B':11}[key[0]]+(1 if '#' in key else -1 if 'b' in key else 0)
    notes=[];chords=[];sections=[];issues=[];adjustments=[];phrases=[];lyric_lines=[]
    cursor=0;pending=[];block=None;section=None;source_notes=[]
    def flush():
        nonlocal block
        if not block:return
        bars=block['bars'];raw=block['lyrics'];flat=[n for b in bars for n in b]
        if not raw:
            for n in flat:n['lyric']='SP'
            aligned=flat
        else:
            joined=' '.join(raw)
            if re.search(r'[A-Za-z]',joined):issues.append({'bar':block['start']//1920+1,'source_line':block['line'],'message':'唱词含英文，当前按谱模式需填写明确的中文读音，避免静默漏词：'+joined})
            parts=joined.split('|')
            if '|' in joined and len(parts)-1==len(bars):
                aligned=[]
                for i,b in enumerate(bars):
                    aligned.extend(allocate(b,parts[i],adjustments,block['start']//1920+i+1,block['line']))
            else:
                aligned=allocate(flat,joined,adjustments,block['start']//1920+1,block['line'])
                if '|' in joined:adjustments.append({'bar':block['start']//1920+1,'kind':'phrase_alignment','message':'歌词小节分隔数与曲谱不同，整句顺序分配，保留每个原音符位置','source_line':block['line']})
            lyric_lines.append(spoken_text(joined))
        for n in aligned:
            n['id']=f'n{len(notes)}';notes.append(n)
        phrases.append({'id':f'p{len(phrases)}','start_tick':block['start'],'end_tick':block['end'],
                        'section_id':section['id'] if section else None,'text':spoken_text(' '.join(raw)),
                        'mode':'spoken' if section and '念白' in section['name'] else 'sing', 'source_line':block['line']})
        block=None
    for line_no,line in lines[1:]:
        numeric_lyric=bool(re.fullmatch(r'\d+\.\d+\s*\|+',line))
        if SECTION.match(line) and len(line)<30:
            flush()
            section={'id':f's{len(sections)}','name':line,'start_tick':cursor};sections.append(section)
            lyric_lines.append(f'[{line}]')
        elif re.fullmatch(r'(?:\s*\([A-G][^)]*\)\s*)+',line):
            flush();pending=re.findall(r'\(([^)]+)\)',line)
        elif not numeric_lyric and '|' in line and re.match(r'^[#b]?[0-7]',line) and re.fullmatch(r'[0-7#b,，\'’./\s|—–-]+',line):
            flush();bars=[];start=cursor
            for index,bar in enumerate(x for x in line.split('|') if x.strip()):
                bar_notes=[];bar_start=cursor;previous=None
                consumed=''
                for m in TOKEN.finditer(bar):
                    if m[6]:
                        if previous:previous['duration_tick']+=PPQ
                        cursor+=PPQ;continue
                    accidental,degree,octave,dots,divide=m.group(1,2,3,4,5)
                    duration=PPQ//int(divide or 1)
                    duration=round(duration*(2-2**(-len(dots)))) if dots else duration
                    if degree!='0':
                        pitch=60+semitone+DEGREES[int(degree)-1]+12*(sum(x in "'’" for x in octave)-sum(x in ',，' for x in octave))+(1 if accidental=='#' else -1 if accidental=='b' else 0)
                        previous={'source_id':f'src{len(source_notes)}','start_tick':cursor,'duration_tick':duration,'midi_pitch':pitch,'lyric':'','source_line':line_no}
                        bar_notes.append(previous);source_notes.append(previous)
                    else:previous=None
                    cursor+=duration
                if cursor-bar_start!=1920:issues.append({'bar':bar_start//1920+1,'message':f'小节时值为 {(cursor-bar_start)/PPQ:g} 拍，当前要求 4/4 共 4 拍','source_line':line_no})
                if index<len(pending):chords.append({'start_tick':bar_start,'duration_tick':cursor-bar_start,'symbol':pending[index]})
                bars.append(bar_notes)
            pending=[];block={'bars':bars,'start':start,'end':cursor,'lyrics':[],'line':line_no}
        elif not numeric_lyric and '|' in line and re.match(r'^[#b]?[0-7]',line):
            issues.append({'bar':cursor//1920+1,'source_line':line_no,'message':'暂不能识别此简谱语法：'+line})
        elif block:
            block['lyrics'].append(line)
        elif section:
            issues.append({'bar':cursor//1920+1,'message':'发现没有对应曲谱的歌词：'+line,'source_line':line_no})
    flush()
    lyrics='\n'.join(lyric_lines)
    expected=normalize_lyrics(lyrics)
    actual=''.join(n['lyric'] for n in notes if n['lyric'] not in ('SP','AP','+'))
    if actual!=expected:raise ValueError('导入后唱词完整性校验失败，请检查歌词与小节分隔')
    warnings=['简谱未标明 1 的绝对八度，暂按 1=C4（随调性移调）；文档音域标注与低音逗号存在冲突，本次将另外生成1=C3对照，不把任一音区认定为原文唯一解释。']
    declared=re.search(r'音域[：:\s]*([^曲\n]+)',text)
    if declared:warnings.append('原文标注音域 '+declared[1]+'；请核对实际简谱音高与声库音域，平台不会静默改动旋律。')
    return {'schema_version':2,'ppq':PPQ,'bpm':bpm,'source_bpm':bpm,'key':key+' Major','title':title,'meter':[4,4],
            'sections':sections,'notes':notes,'chords':chords,'issues':issues,'lyrics':lyrics,
            'duration_tick':cursor,'phrases':phrases,'phrase_breaks_tick':[p['start_tick'] for p in phrases],
            'source_notes':deepcopy(source_notes),'adjustments':adjustments,'warnings':warnings,
            'source_text':text,'alignment_policy':'subdivide_preserve_pitch_and_bar','octave_basis':'1=C4，随调性移调',
            'import_summary':{'source_notes':len(source_notes),'render_notes':len(notes),'syllables':len(expected),'bars':cursor/1920,'duration_seconds':cursor/PPQ*60/bpm,'adjustments':len(adjustments)}}
