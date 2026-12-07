"""Text jianpu import and deterministic score preview."""
import io
import re
import wave
import zipfile
import xml.etree.ElementTree as ET
import numpy as np
import mido

PPQ = 480
DEGREES = [0, 2, 4, 5, 7, 9, 11]

def extract_docx(content):
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        if sum(item.file_size for item in archive.infolist()) > 30_000_000:
            raise ValueError('文档解压后超过 30MB')
        root = ET.fromstring(archive.read('word/document.xml'))
    ns = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
    return '\n'.join(''.join(t.text or '' for t in p.findall('.//w:t', ns)) for p in root.findall('.//w:p', ns))

def parse_text(text):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    title = lines[0][:120] if lines else '导入歌曲'
    notes, chords, sections, issues, lyrics = [], [], [], [], []
    cursor = 0
    pending_chords = []
    last_bars = []
    section = None
    bpm_match = re.search(r'(?:BPM|速度)[：:\s]*(\d+)', text, re.I)
    bpm = int(bpm_match.group(1)) if bpm_match else 72
    for line in lines[1:]:
        if re.match(r'^(主歌|预副歌|副歌|桥段|尾副歌|尾奏)', line) and len(line) < 30:
            section = {'id': f's{len(sections)}', 'name': line, 'start_tick': cursor}
            sections.append(section)
            lyrics.append(f'[{line}]')
            last_bars = []
        elif re.match(r'^\([A-G]', line):
            pending_chords = re.findall(r'\(([A-G][#b]?(?:m|maj|min|sus|dim|aug)?\d*)\)', line)
        elif re.match(r'^[1-7][\s,，.—\-|0-7]*\|', line):
            last_bars = []
            for bar_index, bar in enumerate(part for part in line.split('|') if part.strip()):
                tokens = re.findall(r'[0-7][,，]?|[—-]', bar)
                bar_notes = []
                start = cursor
                previous = None
                for token in tokens:
                    if token in ('—', '-'):
                        if previous is not None:
                            previous['duration_tick'] += PPQ
                    elif token[0] != '0':
                        previous = {'id': f'n{len(notes)}', 'start_tick': cursor, 'duration_tick': PPQ,
                                    'midi_pitch': 60 + DEGREES[int(token[0])-1] - (12 if len(token)>1 else 0), 'lyric': ''}
                        notes.append(previous)
                        bar_notes.append(previous)
                    else:
                        previous = None
                    cursor += PPQ
                if len(tokens) != 4:
                    issues.append({'bar': start//1920+1, 'message': f'小节含 {len(tokens)} 拍，需确认 4/4 时值'})
                if bar_index < len(pending_chords):
                    chords.append({'start_tick': start, 'duration_tick': cursor-start, 'symbol': pending_chords[bar_index]})
                last_bars.append(bar_notes)
            pending_chords = []
        elif last_bars:
            lyric_line = re.sub(r'[|\s]', '', line)
            lyrics.append(lyric_line)
            parts = line.split('|')
            for index, bar_notes in enumerate(last_bars):
                raw = re.sub(r'\s', '', parts[index]) if index < len(parts) else ''
                raw = raw.replace('32.1', '三十二点一')
                chars = list(raw)
                if len(chars) != len(bar_notes):
                    issues.append({'bar': bar_notes[0]['start_tick']//1920+1 if bar_notes else 0,
                                   'message': f'唱词“{raw}”有 {len(chars)} 字，对应 {len(bar_notes)} 个音符，需编辑对齐'})
                for note, char in zip(bar_notes, chars):
                    note['lyric'] = char
            last_bars = []
        elif section and not re.search(r'调性|BPM|拍号|曲风|音域', line):
            lyrics.append(line)
    return {'schema_version': 1, 'ppq': PPQ, 'bpm': max(30, min(300, bpm)), 'key': 'C Major',
            'title': title, 'meter': [4,4], 'sections': sections, 'notes': notes, 'chords': chords,
            'issues': issues, 'lyrics': '\n'.join(lyrics), 'octave_basis': '1=C4，待确认'}

def validate_score(score, confirm=False):
    if not isinstance(score, dict) or score.get('ppq') != 480:
        raise ValueError('谱面 ppq 必须为 480')
    if not 30 <= float(score.get('bpm', 0)) <= 300:
        raise ValueError('BPM 范围为 30 至 300')
    notes = score.get('notes', [])
    if not isinstance(notes,list) or len(notes) > 5000:
        raise ValueError('音符数量超过 5000')
    for note in notes:
        if not isinstance(note,dict) or not all(type(note.get(key)) is int for key in ['start_tick','duration_tick','midi_pitch']):
            raise ValueError('音符位置、时长和音高须为整数')
        if note.get('vocal_rest') and note.get('lyric') not in ('SP','AP'):
            raise ValueError('人声休止只能用于无唱词的SP/AP事件；请先取消休止再填写唱词')
    end = 0
    for note in sorted(notes, key=lambda item: item['start_tick']):
        if note['start_tick'] < end or note['duration_tick'] <= 0 or not 0 <= note['midi_pitch'] <= 127:
            raise ValueError('音符重叠或音高、时长不合法')
        end = note['start_tick'] + note['duration_tick']
        if confirm and not str(note.get('lyric','')).strip():
            raise ValueError('确认前须给每个音符填写唱词，连音可填 +')
    if end / 480 * 60 / score['bpm'] > 600:
        raise ValueError('首期支持最长 10 分钟谱面')
    if confirm and (not notes or score.get('issues')):
        raise ValueError('请完成音符与问题校对后确认')

def midi_bytes(score):
    validate_score(score)
    midi = mido.MidiFile(ticks_per_beat=480)
    track = mido.MidiTrack(); midi.tracks.append(track)
    track.append(mido.MetaMessage('set_tempo', tempo=mido.bpm2tempo(score['bpm'])))
    events = []
    for note in score['notes']:
        if note.get('vocal_rest'):continue
        events.extend([(note['start_tick'], 1, note), (note['start_tick']+note['duration_tick'], 0, note)])
    previous = 0
    for tick, on, note in sorted(events, key=lambda row: (row[0], row[1])):
        track.append(mido.Message('note_on' if on else 'note_off', note=note['midi_pitch'], velocity=90 if on else 0, time=tick-previous))
        previous = tick
    end=max((n['start_tick']+n['duration_tick'] for n in score['notes']),default=0)
    track.append(mido.MetaMessage('end_of_track',time=max(0,end-previous)))
    data=io.BytesIO(); midi.save(file=data); return data.getvalue()

def preview_wav(score, output):
    validate_score(score)
    sr = 24000
    factor = 60 / score['bpm'] / 480
    end = max((n['start_tick']+n['duration_tick'] for n in score['notes']), default=0)
    if not end:
        raise ValueError('谱面没有音符')
    audio = np.zeros(int((end*factor+1)*sr), dtype=np.float32)
    for note in score['notes']:
        if note.get('vocal_rest'):continue
        start = int(note['start_tick']*factor*sr)
        length = int(note['duration_tick']*factor*sr)
        t=np.arange(length)/sr
        frequency=440*2**((note['midi_pitch']-69)/12)
        envelope=np.minimum(t/.015,1)*np.minimum((length/sr-t)/.08,1)
        tone=(np.sin(2*np.pi*frequency*t)+.25*np.sin(4*np.pi*frequency*t))*envelope*.25
        audio[start:start+length]+=tone.astype(np.float32)
    with wave.open(str(output),'wb') as stream:
        stream.setnchannels(1); stream.setsampwidth(2); stream.setframerate(sr)
        stream.writeframes((np.clip(audio,-1,1)*32767).astype('<i2').tobytes())
