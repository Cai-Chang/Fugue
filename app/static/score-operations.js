// Shared, side-effect-free operations on the platform's 480 PPQ note events.
(function(root){
  const clone=notes=>notes.map(note=>({...note}));
  function at(notes,index){if(!Number.isInteger(index)||index<0||index>=notes.length)throw Error('音符已变化，请重新选择');return notes[index]}
  function room(notes){if(notes.length>=5000)throw Error('谱面最多支持5000个事件')}
  function end(notes){return Math.max(0,...notes.map(n=>n.start_tick+n.duration_tick))}
  function split(notes,index,id){
    room(notes);const note=at(notes,index);
    if(note.start_tick%60||note.duration_tick%60)throw Error('当前音不在1/32音符网格上，请先校准起点与时值');
    if(note.duration_tick<120)throw Error('当前音已是最短可拆分时值，不能继续拆分');
    const first=Math.floor(note.duration_tick/120)*60,second=note.duration_tick-first;
    const result=clone(notes);result[index].duration_tick=first;
    result.splice(index+1,0,{...note,id,start_tick:note.start_tick+first,duration_tick:second,lyric:note.vocal_rest?note.lyric:''});
    return result;
  }
  function remove(notes,index){at(notes,index);return clone(notes).filter((_,i)=>i!==index)}
  function append(notes,id){
    room(notes);const result=clone(notes),start=end(notes);
    result.push({id,start_tick:start,duration_tick:480,midi_pitch:notes.length?notes[notes.length-1].midi_pitch:60,lyric:''});return result;
  }
  function update(notes,index,field,value){
    at(notes,index);const result=clone(notes),note=result[index];
    if(field==='lyric'){
      note.lyric=String(value);if(!['SP','AP'].includes(note.lyric))delete note.vocal_rest;
    }else if(field==='midi_pitch'){
      if(!Number.isInteger(value)||value<0||value>127)throw Error('音高须为0至127的整数');note.midi_pitch=value;
    }else if(field==='duration_tick'){
      if(!Number.isInteger(value)||value<60||value%60)throw Error('时值须为0.125拍的整数倍，至少0.125拍');
      const stop=note.start_tick+value;
      if(notes.some((n,i)=>i!==index&&note.start_tick<n.start_tick+n.duration_tick&&stop>n.start_tick))throw Error('时值与其他音符重叠；可先用＋拆分，或缩短时值');
      note.duration_tick=value;
    }else throw Error('不支持的音符字段');
    return result;
  }
  const api={split,remove,append,update,end};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.ScoreOps=api;
})(globalThis);
