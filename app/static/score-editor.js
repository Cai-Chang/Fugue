// Draft-only editing, bounded undo, and explicit invalidation of stale ABC.
(function(){
  let history=[],context=null;
  const uid=()=>crypto.randomUUID?.()||'note-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2);
  function ensureContext(){if(!context||context.score!==score||context.project!==selected||context.version!==versionId){history=[];context={score,project:selected,version:versionId}}}
  function refresh(){
    ensureContext();summary();$('undoScoreEdit').disabled=!history.length;
    $('appendScoreNote').disabled=!score||score.notes.length>=5000;
    $('scoreIssuesLabel').hidden=!(score?.issues||[]).length;
    $('notes').querySelectorAll('[data-score-op="split"]').forEach(b=>{
      const n=score.notes[Number(b.dataset.index)];
      if(!n){b.disabled=true;return} // DOM rows may still describe the previous array until redraw.
      b.disabled=n.duration_tick<120||n.duration_tick%60!==0||n.start_tick%60!==0||score.notes.length>=5000;
      if(b.disabled)b.title='此音无法再拆分：至少需要0.25拍，且位于1/32音符网格';
    });
  }
  function summary(){const end=ScoreOps.end(score.notes),meter=score.meter||[4,4],bar=480*4*meter[0]/meter[1];$('scoreSummary').textContent=`${score.notes.length} 个谱面事件（${score.notes.filter(n=>n.vocal_rest).length}个人声休止） · ${Math.ceil(end/bar)} 小节 · ${Math.round(end/480*60/Number($('bpm').value||score.bpm))} 秒 · ${score.octave_basis||score.key}`}
  function dirty(){
    $('scoreJson').value=JSON.stringify(score,null,2);$('saveState').textContent='谱面有未保存修改';
    abcInspection=null;$('abcScore').value='';$('abcInfo').textContent='谱面已修改，请重新从当前曲谱转换 ABC，再按谱生成。';
    summary();refresh();
  }
  function commit(notes){
    ensureContext();history.push(structuredClone(score.notes));if(history.length>30)history.shift();score.notes=notes;dirty();
  }
  function changeInput(input){
    const index=Number(input.dataset.index),field=input.dataset.field,old=score.notes[index];
    if(!old)return;
    try{
      if(field!=='lyric'&&!input.value.trim())throw Error('请输入有效数值');
      const value=field==='lyric'?input.value:Number(input.value)*(field==='duration_tick'?480:1);
      if(value===old[field])return;
      commit(ScoreOps.update(score.notes,index,field,value));
    }catch(error){input.value=field==='duration_tick'?old.duration_tick/480:old[field];toast(error.message)}
  }
  function redraw(focusIndex=null){
    const scroll=$('notes').closest('.table-scroll').scrollTop;renderScore();$('notes').closest('.table-scroll').scrollTop=scroll;
    if(focusIndex!==null){const input=$('notes').querySelector(`input[data-index="${focusIndex}"][data-field="lyric"]`);input?.focus({preventScroll:true});input?.scrollIntoView({block:'nearest'})}
  }
  $('notes').addEventListener('click',event=>run(()=>{
    const button=event.target.closest('[data-score-op]');if(!button||button.disabled)return;
    const index=Number(button.dataset.index),op=button.dataset.scoreOp;
    if(op==='split'){
      commit(ScoreOps.split(score.notes,index,uid()));redraw(index+1);toast('已拆成两个同音音符，总时值不变；请填写新行唱词');
    }else if(op==='delete'){
      const before=ScoreOps.end(score.notes);commit(ScoreOps.remove(score.notes,index));redraw();
      toast(ScoreOps.end(score.notes)<before?'已删除末尾音符，谱面尾部缩短；可撤销':'已删除该音，其余音符位置保留，原位置成为空拍；可撤销');
    }
  }));
  $('appendScoreNote').onclick=()=>run(()=>{if(!score)throw Error('请先选择项目');commit(ScoreOps.append(score.notes,uid()));redraw(score.notes.length-1);toast('已在末尾添加一拍，请填写音高与唱词；谱面时长相应增加')});
  $('undoScoreEdit').onclick=()=>run(()=>{ensureContext();if(!history.length)return;score.notes=history.pop();dirty();redraw();toast('已撤销上一次谱面修改')});
  window.scoreEditor={refresh,changeInput};
})();
