// The assistant edits only the current draft. Save/generate persists a score version.
let lyricsCandidate=null,lyricsBase=null,lyricsUndo=null,lyricsBusy=false;
function agentContext(){return JSON.stringify([selected,$('lyrics').value,$('songTitle').value,versionId])}
function updateAgentMode(){const format=$('lyricsAgentMode').value==='format';$('agentThemeLabel').hidden=format;$('agentSourceLabel').hidden=!format;$('agentModelFormatLabel').hidden=!format;$('runLyricsAgent').textContent=format?'整理歌词并预览':'生成歌词预览';lyricsCandidate=null;$('lyricsAgentPreview').hidden=true}
function updateLlmMode(){const local=$('llmMode').value==='local';$('llmModelLabel').hidden=local;$('llmKeyLabel').hidden=local}
async function loadLlmSettings(){const s=await api('/lyrics-agent/settings');$('llmMode').value=s.mode;$('llmModel').value=s.model;$('llmKey').value='';$('llmState').textContent=(s.key_configured?'已保存 DeepSeek Key（不回显）':'尚未设置 DeepSeek Key')+'；'+(s.local_ready?'本地接口已配置':'本地接口已预留，尚未部署模型');updateLlmMode()}
async function saveLlmSettings(clear=false){await api('/lyrics-agent/settings',{method:'PUT',body:{mode:$('llmMode').value,model:$('llmModel').value,api_key:$('llmKey').value,clear_key:clear}});await loadLlmSettings()}
$('openLyricsAgent').onclick=()=>run(async()=>{if(!selected)throw Error('请先创建项目');$('agentSource').value=$('lyrics').value;$('lyricsAgentStatus').textContent='';lyricsCandidate=null;$('lyricsAgentPreview').hidden=true;$('lyricsAgentDialog').showModal();await loadLlmSettings()});
$('closeLyricsAgent').onclick=()=>$('lyricsAgentDialog').close();
$('lyricsAgentMode').onchange=updateAgentMode;$('llmMode').onchange=updateLlmMode;
$('saveLlm').onclick=()=>run(async()=>{await saveLlmSettings();toast('模型设置已保存')});
$('clearLlm').onclick=()=>run(async()=>{if(confirm('删除当前账号保存的 DeepSeek Key？')){await saveLlmSettings(true);toast('已删除 Key')}});
$('testLlm').onclick=()=>run(async()=>{$('testLlm').disabled=true;try{await saveLlmSettings();$('llmState').textContent='正在测试连接…';const r=await api('/lyrics-agent/test',{method:'POST'});$('llmState').textContent='连接成功 · '+r.model}catch(e){$('llmState').textContent=e.message;throw e}finally{$('testLlm').disabled=false}});
$('runLyricsAgent').onclick=()=>run(async()=>{
  if(lyricsBusy)return;lyricsBusy=true;const pid=selected;lyricsBase=agentContext();lyricsCandidate=null;$('lyricsAgentPreview').hidden=true;$('runLyricsAgent').disabled=true;$('lyricsAgentStatus').textContent='正在处理，请稍候…';
  try{
    const format=$('lyricsAgentMode').value==='format',useModel=!format||$('agentModelFormat').checked;
    const request={mode:format?'format':'generate',style:$('prompt').value,use_model:useModel,...(format?{source:$('agentSource').value,title:$('songTitle').value}:{theme:$('agentTheme').value})};
    if(useModel)await saveLlmSettings();
    const result=await api('/projects/'+pid+'/lyrics-agent',{method:'POST',body:request});
    if(selected!==pid)throw Error('项目已切换，请重新生成预览');
    lyricsCandidate={...result,pid,mode:format?'format':'generate',source:$('agentSource').value};$('agentResultTitle').value=result.title;$('agentResultLyrics').value=result.lyrics;$('agentWarnings').textContent=(result.warnings||[]).join(' ')+' · '+result.model;$('lyricsAgentPreview').hidden=false;$('lyricsAgentStatus').textContent='预览已就绪，请确认后填入。';
  }catch(e){$('lyricsAgentStatus').textContent=e.message;throw e}finally{lyricsBusy=false;$('runLyricsAgent').disabled=false}
});
$('applyLyricsAgent').onclick=()=>run(()=>{
  if(!lyricsCandidate||lyricsCandidate.pid!==selected)throw Error('请重新生成当前项目的预览');
  if(agentContext()!==lyricsBase)throw Error('工作台歌词或版本已变化，请重新预览，避免覆盖修改');
  lyricsUndo={pid:selected,lyrics:$('lyrics').value,title:$('songTitle').value,score:structuredClone(score),abc:$('abcScore').value,inspection:abcInspection,engine:$('engine').value,mode:$('yue2Mode').value};
  const changed=$('lyrics').value!==lyricsCandidate.lyrics;
  // A newly written song cannot inherit the previous song's note alignment.
  if(changed&&(lyricsCandidate.mode==='generate'||lyricsCandidate.source!==$('lyrics').value)){score={schema_version:1,ppq:480,bpm:Number($('bpm').value),key:$('key').value,meter:[4,4],notes:[],chords:[],sections:[],issues:[],lyrics:''};$('abcScore').value='';abcInspection=null;if($('engine').value==='yue2')$('yue2Mode').value='lyrics_full';updateEngine()}
  $('lyrics').value=lyricsCandidate.lyrics;$('songTitle').value=$('agentResultTitle').value.trim()||lyricsCandidate.title;score.lyrics=$('lyrics').value;score.title=$('songTitle').value;renderScore();$('saveState').textContent='助手已填入 · 尚未保存';$('undoLyrics').hidden=false;$('lyricsAgentDialog').close();toast('名称和歌词已填入；可保存版本或生成歌曲');lyricsCandidate=null;
});
$('undoLyrics').onclick=()=>run(()=>{if(!lyricsUndo||lyricsUndo.pid!==selected)throw Error('请返回原项目再撤销');if(!confirm('恢复填入助手结果之前的草稿？'))return;score=lyricsUndo.score;$('lyrics').value=lyricsUndo.lyrics;$('songTitle').value=lyricsUndo.title;$('abcScore').value=lyricsUndo.abc;abcInspection=lyricsUndo.inspection;$('engine').value=lyricsUndo.engine;$('yue2Mode').value=lyricsUndo.mode;updateEngine();renderScore();$('saveState').textContent='已撤销填入 · 尚未保存';lyricsUndo=null;$('undoLyrics').hidden=true});
