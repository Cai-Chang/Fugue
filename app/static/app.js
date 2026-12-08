const $=id=>document.getElementById(id);
let selected=null, project=null, score=null, versionId=null, refreshing=false;
let capabilities={ace_ready:false,yue2:{ready:false,enabled:false}},abcInspection=null;
const escapeHtml=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function toast(message){$('toast').textContent=message;$('toast').hidden=false;clearTimeout(window.toastTimer);window.toastTimer=setTimeout(()=>$('toast').hidden=true,5000)}
async function api(path,options={}){
  const headers={'X-Music-Client':'web',...options.headers};
  if(options.body&&!(options.body instanceof FormData)){headers['Content-Type']='application/json';options.body=JSON.stringify(options.body)}
  const response=await fetch('/api/v1'+path,{...options,headers});
  if(response.status===401){$('login').hidden=false;$('workspace').hidden=true;selected=null;project=null;score=null;versionId=null}
  const data=await response.json();
  if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:JSON.stringify(data.detail));
  return data;
}
async function run(action){try{await action()}catch(error){toast(error.message)}}
let authMode='login';
function setAuthMode(mode){authMode=mode;const register=mode==='register';$('loginTab').classList.toggle('active',!register);$('registerTab').classList.toggle('active',register);$('loginTab').setAttribute('aria-selected',String(!register));$('registerTab').setAttribute('aria-selected',String(register));$('confirmPasswordLabel').hidden=!register;$('confirmPassword').required=register;$('confirmPassword').value='';$('registrationHint').hidden=!register;$('legacyLoginHint').hidden=register;$('password').minLength=register?8:0;$('password').placeholder=register?'设置至少8位密码':'输入登录密码';$('password').autocomplete=register?'new-password':'current-password';$('authTitle').textContent=register?'从这里，开启新的创作':'欢迎回到赋格';$('authSubtitle').textContent=register?'创建账号，让灵感拥有自己的空间。':'登录账号，继续你的创作。';$('authSubmit').textContent=register?'创建账号，开启创作 ↗':'登录，开始创作 ↗';$('loginError').textContent=''}
$('loginTab').onclick=()=>setAuthMode('login');$('registerTab').onclick=()=>setAuthMode('register');
$('togglePassword').onclick=()=>{const show=$('password').type==='password';$('password').type=show?'text':'password';$('togglePassword').textContent=show?'隐藏':'显示';$('togglePassword').setAttribute('aria-label',show?'隐藏密码':'显示密码')};
$('loginForm').onsubmit=async event=>{event.preventDefault();if(authMode==='register'&&$('password').value!==$('confirmPassword').value){$('loginError').textContent='两次输入的密码不一致';return}$('authSubmit').disabled=true;$('loginError').textContent='';try{await api(authMode==='register'?'/register':'/login',{method:'POST',body:{username:$('username').value.trim(),password:$('password').value}});$('password').value='';$('confirmPassword').value='';await boot()}catch(error){$('loginError').textContent=error.message}finally{$('authSubmit').disabled=false}};
async function boot(){
  const me=await api('/me');if(new URLSearchParams(location.search).get('next')==='video'){location.replace('/video.html');return}capabilities.user=me;$('accountIdentity').textContent=me.username+(me.role==='admin'?' · 管理员':'');$('login').hidden=true;$('workspace').hidden=false;
  await loadProjects();await status();await loadGenrePresets();
  const entry=new URLSearchParams(location.search);
  if(entry.has('project')){const target=document.querySelector('[data-project="'+CSS.escape(entry.get('project'))+'"]');if(target)await openProject(entry.get('project'))}
  if(entry.get('new')==='music')$('newProject').click();
  if(entry.get('trash')==='1')await run(showTrash);
  if(entry.has('project')||entry.has('new')||entry.has('trash'))history.replaceState(null,'','/'+location.hash);
}
async function status(){const data=await api('/status');capabilities={...data,user:capabilities.user};$('modelStatus').textContent='音乐 · 视频创作空间';updateEngine()}
function isPure(){return $('engine').value==='yue2'&&$('yue2Mode').value.startsWith('lyrics_')}
function updateEngine(){const y=$('engine').value==='yue2',pure=isPure(),c=capabilities.yue2||{};$('yue2Panel').hidden=!y;document.querySelector('.columns').classList.toggle('pure-lyrics',pure);for(const id of ['bpm','key','duration'])$(id).closest('label').hidden=pure;$('scoreControls').hidden=pure;$('pureLyricsHint').hidden=!pure;$('loadLyricsDemo').hidden=true;$('reference').closest('label').hidden=y;$('scorePanel').hidden=pure;$('reference').disabled=y;$('strengthLabel').hidden=y||!$('reference').value;$('duration').readOnly=y;$('duration').disabled=pure;$('key').disabled=pure;$('bpm').disabled=pure;$('durationLabel').textContent=pure?'实际时长由模型决定':'时长 / 秒';if(y&&!pure&&abcInspection)$('duration').value=abcInspection.seconds;$('generate').disabled=y?!c.ready:!capabilities.ace_ready;$('generate').textContent=y?(pure?'使用完整歌词生成歌曲 ↗':'使用歌词与 ABC 生成歌曲 ↗'):'生成 AI 音乐 ↗';$('yue2State').textContent=c.reason||'正在获取引擎状态';$('enableYue2').hidden=!!c.enabled||capabilities.user?.role!=='admin';$('disableYue2').hidden=!c.enabled||capabilities.user?.role!=='admin'}
async function loadProjects(){
  const projects=await api('/projects');
  $('projects').innerHTML=projects.map(p=>`<div class="project-row"><button class="${p.id===selected?'active':''}" data-project="${p.id}">${escapeHtml(p.name)}</button><button class="project-delete" data-delete="${p.id}" title="删除项目（可恢复）" aria-label="删除项目 ${escapeHtml(p.name)}">×</button></div>`).join('');
  $('projects').querySelectorAll('[data-project]').forEach(button=>button.onclick=()=>run(()=>openProject(button.dataset.project)));
  $('projects').querySelectorAll('[data-delete]').forEach(b=>b.onclick=()=>run(()=>removeProject(b.dataset.delete)));
  if(!selected&&projects.length)await openProject(projects[0].id);
}
async function openProject(id){
  const changed=selected!==id;selected=id;project=await api('/projects/'+id);
  $('projectTitle').textContent=project.name;$('empty').hidden=true;$('editor').hidden=false;
  $('versions').innerHTML=project.versions.map((v,i)=>`<option value="${v.id}">版本 ${project.versions.length-i}${v.confirmed?' · 已确认':''} · ${escapeHtml(v.content.octave_basis||'')} · ${v.content.bpm} BPM · ${new Date(v.created*1000).toLocaleTimeString()}</option>`).join('');
  if(project.versions.length)loadVersion(project.versions[0]);
  else{score={schema_version:1,ppq:480,bpm:72,key:'C Major',meter:[4,4],notes:[],chords:[],sections:[],issues:[],lyrics:''};versionId=null;renderScore();$('lyrics').value='';$('songTitle').value=''}
  const previous=$('reference').value;
  $('reference').innerHTML='<option value="">从歌词生成</option>'+project.assets.filter(a=>a.kind==='reference').map(a=>`<option value="${a.id}">${escapeHtml(a.name)}</option>`).join('');
  if(project.assets.some(a=>a.id===previous))$('reference').value=previous;
  const priorDoc=$('calibrationSource').value;const docs=project.assets.filter(a=>a.kind==='source'&&/\.docx$/i.test(a.name));
  $('calibrationSource').innerHTML=docs.map(a=>`<option value="${escapeHtml(a.id)}">${escapeHtml(a.name)}</option>`).join('');if(docs.some(a=>a.id===priorDoc))$('calibrationSource').value=priorDoc;$('calibrateWord').disabled=!docs.length;
  renderJobs();await loadProjects();
  if(changed){$('abcScore').value='';abcInspection=null}updateEngine();
}
function loadVersion(version){versionId=version.id;score=structuredClone(version.content);$('songTitle').value=score.title||'';$('lyrics').value=score.lyrics||'';$('bpm').value=score.bpm;$('key').value=score.key||'C Major';$('saveState').textContent=version.confirmed?'已确认版本':'草稿版本';renderScore()}
function renderScore(){
  window.updateStudioDraft?.();
  $('scoreJson').value=JSON.stringify(score,null,2);
  const end=Math.max(0,...score.notes.map(n=>n.start_tick+n.duration_tick));
  $('scoreSummary').textContent=`${score.notes.length} 个谱面事件（${score.notes.filter(n=>n.vocal_rest).length}个人声休止） · ${Math.ceil(end/1920)} 小节 · ${Math.round(end/480*60/score.bpm)} 秒 · ${score.octave_basis||score.key}`;
  $('issues').innerHTML=(score.issues||[]).map(i=>`<div>第 ${i.bar} 小节 · ${escapeHtml(i.message)}</div>`).join('');
  $('notes').innerHTML=score.notes.map((n,i)=>`<tr class="${n.vocal_rest?'score-rest-row':''}"><td>${(n.start_tick/480+1).toFixed(3).replace(/0$/,'')}${n.vocal_rest?'<small class="rest-badge">休止</small>':''}</td><td><input aria-label="音高" type="number" min="0" max="127" step="1" value="${n.midi_pitch}" data-index="${i}" data-field="midi_pitch"></td><td><input aria-label="时值" type="number" min="0.125" step="0.125" value="${n.duration_tick/480}" data-index="${i}" data-field="duration_tick"></td><td><input aria-label="唱词" value="${escapeHtml(n.lyric)}" data-index="${i}" data-field="lyric"></td><td><div class="score-row-actions"><button type="button" data-score-op="split" data-index="${i}" title="将此音拆成两个同音音符，保留总时值" aria-label="拆分第${i+1}行音符">＋</button><button type="button" class="score-remove" data-score-op="delete" data-index="${i}" title="删除此音符，保留其余音符位置；可撤销" aria-label="删除第${i+1}行音符">−</button></div></td></tr>`).join('');
  $('notes').querySelectorAll('input').forEach(input=>input.onchange=()=>window.scoreEditor.changeInput(input));
  window.scoreEditor?.refresh();
}
async function save(confirm=false){
  if(!selected)throw Error('请先创建项目');
  score.title=$('songTitle').value.trim();score.lyrics=$('lyrics').value;score.bpm=Number($('bpm').value);score.key=$('key').value;
  const result=await api('/projects/'+selected+'/score-versions',{method:'POST',body:{content:score,confirm}});
  versionId=result.id;await openProject(selected);toast(confirm?'已保存确认版本':'已保存新版本');return result.id;
}
const jobLabels={queued:'等待执行',running:'执行中',succeeded:'已完成',needs_review:'已生成 · 待试听',accepted:'试听通过',rejected:'试听未通过',archived:'已归档',failed:'执行失败',canceled:'已取消'};
function jobProgressMarkup(job){const p=job.progress||{},active=['queued','running'].includes(job.state),determinate=p.determinate&&Number.isFinite(p.value);if(!active&&!determinate)return '';const value=determinate?Math.max(0,Math.min(100,p.value)):0;return `<div class="progress-meta"><span>${escapeHtml(p.detail||'等待模型反馈')}</span><span>${determinate?(active?'本阶段 ':'')+Math.round(value)+'%':'处理中'}</span></div><div class="progress-track ${determinate?'':'indeterminate'} ${active?'':'complete'}" role="progressbar" aria-label="${active?'当前阶段进度':'音频生成进度'}" aria-valuemin="0" aria-valuemax="100" ${determinate?`aria-valuenow="${value}"`:''}><span style="width:${determinate?value:32}%"></span></div>`}
function renderJobs(){
  const container=$('jobs');$('jobCount').textContent=project.jobs.length+' 个任务';
  if(!project.jobs.length){container.innerHTML='<p class="hint jobs-empty">生成的音乐和谱面试听会保存在这里。</p>';return}
  container.querySelector('.jobs-empty')?.remove();const ids=new Set(project.jobs.map(j=>j.id));container.querySelectorAll('[data-job-id]').forEach(r=>{if(!ids.has(r.dataset.jobId))r.remove()});
  project.jobs.forEach((job,index)=>{
    const signature=JSON.stringify([job.type,job.state,job.asset_id,job.error,job.outputs?.filter(o=>o.role!=='mp3'),job.mode_label,job.song_title]);
    let row=container.querySelector(`[data-job-id="${CSS.escape(job.id)}"]`);
    if(!row||row.dataset.signature!==signature){
      const replacement=document.createElement('div');replacement.className='job';replacement.dataset.jobId=job.id;replacement.dataset.signature=signature;
      const modeTitle=job.type==='generate_yue2'?(job.mode_label||'YuE2 按谱歌曲'):(job.type==='preview'?'曲谱旋律试听':'AI 音乐生成');
      const title=job.song_title||modeTitle;
      replacement.innerHTML=`<div><div class="job-title">${escapeHtml(title)} · ${escapeHtml(jobLabels[job.state]||job.state)}</div><div class="job-time">${job.song_title?escapeHtml(modeTitle)+'<br>':''}${new Date(job.created*1000).toLocaleString()}</div></div><div class="job-content">${job.asset_id?`<audio controls preload="none" src="/api/v1/assets/${encodeURIComponent(job.asset_id)}/download"></audio>`:''}<div class="job-stage"></div><div class="job-progress"></div>${job.error?`<div class="error">${escapeHtml(job.error)}</div>`:''}</div><div class="job-actions"></div>`;
      const actions=replacement.querySelector('.job-actions');
      if(job.asset_id){const downloads=document.createElement('div');downloads.className='audio-downloads';const mp3=document.createElement('a');mp3.href='/api/v1/assets/'+encodeURIComponent(job.asset_id)+'/download?format=mp3';mp3.textContent='下载MP3';mp3.className='download-mp3';mp3.title='256 kbps · 历史歌曲首次下载时自动转换并缓存';const wav=document.createElement('a');wav.href='/api/v1/assets/'+encodeURIComponent(job.asset_id)+'/download';wav.textContent='下载原始WAV';wav.className='download-wav';downloads.append(mp3,wav);actions.append(downloads)}
      if(['queued','running'].includes(job.state)){const b=document.createElement('button');b.className='quiet';b.textContent='取消';b.onclick=()=>run(async()=>{b.disabled=true;try{await api('/jobs/'+job.id+'/cancel',{method:'POST'});await refreshJobs()}finally{b.disabled=false}});actions.append(b)}
      if(job.type==='generate_yue2'){const details=document.createElement('details');const summary=document.createElement('summary');summary.textContent='生成文件';details.append(summary);for(const output of job.outputs||[]){if(['mix','mp3'].includes(output.role))continue;const a=document.createElement('a');a.href='/api/v1/assets/'+encodeURIComponent(output.id)+'/download';a.textContent=output.name;details.append(a)}if(details.children.length>1)actions.append(details)}
      if(['failed','canceled'].includes(job.state)){const b=document.createElement('button');b.className='quiet';b.textContent='重新生成';b.onclick=()=>run(async()=>{b.disabled=true;try{await api('/jobs/'+job.id+'/retry',{method:'POST'});await refreshJobs()}finally{b.disabled=false}});actions.append(b)}
      if(!['queued','running'].includes(job.state)){const b=document.createElement('button');b.className='quiet delete-job';b.textContent='删除记录';b.dataset.deleteJob=job.id;b.onclick=()=>run(async()=>{if(!confirm('将这条生成记录移入记录回收站？音频文件保留，可恢复。'))return;b.disabled=true;try{await api('/jobs/'+job.id,{method:'DELETE'});await refreshJobs();toast('记录已移入回收站，音频保留')}finally{b.disabled=false}});actions.append(b)}
      if(row)row.replaceWith(replacement);else container.insertBefore(replacement,container.children[index]||null);row=replacement;
    }
    // Update only text and progress while polling; keep existing audio nodes.
    row.querySelector('.job-stage').textContent=job.stage;row.querySelector('.job-progress').innerHTML=jobProgressMarkup(job);
  });
}
async function showJobTrash(){if(!selected)return;const pid=selected;const rows=await api('/projects/'+pid+'/job-trash');$('jobTrashList').replaceChildren();if(!rows.length)$('jobTrashList').textContent='暂无已删除的生成记录';for(const job of rows){const row=document.createElement('div');row.className='trash-row';const text=document.createElement('span');text.textContent=(jobLabels[job.state]||job.state)+' · '+new Date(job.created*1000).toLocaleString();const b=document.createElement('button');b.textContent='恢复';b.onclick=()=>run(async()=>{b.disabled=true;await api('/jobs/'+job.id+'/restore',{method:'POST'});if(selected===pid){const latest=await api('/projects/'+pid);project.jobs=latest.jobs;renderJobs();await showJobTrash()}toast('记录已恢复，不会重新执行生成')});row.append(text,b);$('jobTrashList').append(row)}if(!$('jobTrashDialog').open)$('jobTrashDialog').showModal()}
async function refreshJobs(){
  if(!selected||refreshing)return;refreshing=true;
  try{const data=await api('/projects/'+selected);if(JSON.stringify(data.jobs)!==JSON.stringify(project.jobs)){project.jobs=data.jobs;renderJobs()}}finally{refreshing=false}
}
async function submit(type){
  if(!selected)throw Error('请先创建项目');
  const abc=$('abcScore').value;
  if(type==='generate_yue2'){
    if(!$('lyrics').value.trim())throw Error('请填写完整歌词');
    if(!isPure())abcInspection=await api('/yue2/validate',{method:'POST',body:{abc,mode:$('yue2Mode').value}});
  }
  const vid=await save(false);
  $('abcScore').value=abc;
  const result=await api('/jobs',{method:'POST',headers:{'Idempotency-Key':crypto.randomUUID?.()||String(Date.now())+Math.random()},body:{project_id:selected,type,title:$('songTitle').value.trim(),score_version_id:vid,prompt:$('prompt').value,lyrics:$('lyrics').value,bpm:Number($('bpm').value),key:$('key').value,duration:type==='generate_yue2'?(isPure()?240:Math.max(10,abcInspection?.seconds||10)):Number($('duration').value),seed:Number($('seed').value),reference_asset_id:type==='generate_yue2'?null:($('reference').value||null),cover_strength:Number($('strength').value),abc:type==='generate_yue2'&&!isPure()?abc:'',yue2_mode:$('yue2Mode').value}});
  await refreshJobs();toast('任务已加入队列');return result;
}
$('save').onclick=()=>run(()=>save());
$('generate').onclick=()=>run(async()=>{$('generate').disabled=true;try{await submit($('engine').value==='yue2'?'generate_yue2':'generate_song')}finally{updateEngine()}});
$('preview').onclick=()=>run(()=>submit('preview'));
$('confirm').onclick=()=>run(async()=>{
  if(score.issues.length&&!confirm('请确认已通过音符表或 JSON 修正全部校对问题。确定后清除问题并验证保存。'))return;
  score.issues=[];await save(true);
});
$('midi').onclick=()=>run(async()=>{const vid=await save();window.location.href='/api/v1/versions/'+vid+'/midi'});
$('applyJson').onclick=()=>run(()=>{score=JSON.parse($('scoreJson').value);if(!Array.isArray(score.notes))throw Error('缺少 notes 数组');renderScore();toast('已应用，请保存版本')});
$('versions').onchange=()=>loadVersion(project.versions.find(v=>v.id===$('versions').value));
$('reference').onchange=()=>{$('strengthLabel').hidden=!$('reference').value};
$('file').onchange=()=>run(async()=>{
  if(!selected)throw Error('请先创建项目');const file=$('file').files[0];if(!file)return;
  const body=new FormData();body.append('file',file);toast('正在导入文件');
  const result=await api('/projects/'+selected+'/imports',{method:'POST',body});await openProject(selected);
  if(result.abc){$('abcScore').value=result.abc;abcInspection=result.inspection;$('engine').value='yue2';updateEngine()}
  if(result.reference){$('reference').value=result.asset_id;$('strengthLabel').hidden=false}
  $('file').value='';toast(result.reference?'已上传参考音频':'已导入，请校对曲谱与歌词');
});
function newProject(){$('projectDialog').showModal();$('projectName').focus()}
$('newProject').onclick=newProject;$('firstProject').onclick=newProject;
$('closeDialog').onclick=()=>$('projectDialog').close();
$('projectForm').onsubmit=event=>{event.preventDefault();run(async()=>{const result=await api('/projects',{method:'POST',body:{name:$('projectName').value}});$('projectDialog').close();$('projectName').value='';await openProject(result.id)})};
$('logout').onclick=()=>run(async()=>{await api('/logout',{method:'POST'});location.reload()});
$('engine').onchange=updateEngine;
$('performancePreset').onchange=()=>run(async()=>{const name=$('performancePreset').value;if(name==='custom')return;const template=capabilities.yue2_presets?.[name];if(!template)throw Error('请刷新页面加载风格预设');const bpm=Number($('bpm').value);$('prompt').value=template.replaceAll('{bpm}',String(bpm)).replaceAll('{half_bpm}',String(bpm/2));toast('已填入演唱与编配提示，实际效果待试听')});
$('prompt').oninput=()=>{$('performancePreset').value='custom';selectGenre(null)};
$('calibrateWord').onclick=()=>run(async()=>{if(!$('calibrationSource').value)throw Error('请先导入原始Word');const r=await api(`/projects/${selected}/yue2-calibrations`,{method:'POST',body:{source_asset_id:$('calibrationSource').value,basis:$('octaveBasis').value,bpm:Number($('bpm').value),lyrics:$('lyrics').value}});await openProject(selected);$('abcScore').value=r.abc;abcInspection=r.inspection;$('abcInfo').textContent=`已保留${r.report.syllables}个歌词字、${r.report.source_note_count}个原音符；${r.report.adjustments.length}项配字解释已记录。音区和实际演唱待试听。`;$('calibrationReport').href='/api/v1/assets/'+r.report_asset_id+'/download';$('calibrationReport').hidden=false;updateEngine();toast('校准已另存为草稿，原Word和旧版本保留')});
$('abcScore').oninput=()=>{abcInspection=null;$('abcInfo').textContent='ABC已修改，提交前会重新检查。'};
$('convertAbc').onclick=()=>run(async()=>{if(!score)throw Error('请先导入曲谱');const draft=structuredClone(score);draft.bpm=Number($('bpm').value);draft.key=$('key').value;const r=await api('/yue2/score',{method:'POST',body:{content:draft,mode:$('yue2Mode').value}});$('abcScore').value=r.abc;abcInspection=r.inspection;$('abcInfo').textContent=`${r.inspection.vocal_notes}个旋律音符，约${r.inspection.seconds}秒。`+r.warnings.join('；');updateEngine()});
$('validateAbc').onclick=()=>run(async()=>{abcInspection=await api('/yue2/validate',{method:'POST',body:{abc:$('abcScore').value,mode:$('yue2Mode').value}});$('abcInfo').textContent=`曲谱结构通过：${abcInspection.vocal_notes}个音符，${abcInspection.tempo} BPM，约${abcInspection.seconds}秒。实际演唱仍需试听。`;updateEngine()});
$('disableYue2').onclick=()=>run(async()=>{await api('/engines/yue2',{method:'PUT',body:{enabled:false}});$('engine').value='ace_step';await status();await refreshJobs();toast('YuE2已停用，已切回原版ACE-Step')});
$('enableYue2').onclick=()=>run(async()=>{await api('/engines/yue2',{method:'PUT',body:{enabled:true}});await status();toast('YuE2研究测试引擎已启用')});
setInterval(()=>{if(!document.hidden&&!$('workspace').hidden)run(refreshJobs)},3000);
setInterval(()=>{if(!document.hidden&&!$('workspace').hidden)run(status)},30000);


$('phraseBreathing').onclick=()=>run(async()=>{const content=JSON.parse($('scoreJson').value);content.lyrics=$('lyrics').value;content.bpm=Number($('bpm').value);const r=await api(`/projects/${selected}/phrase-breathing`,{method:'POST',body:{content,mode:$('yue2Mode').value}});await openProject(selected);$('abcScore').value=r.abc;abcInspection=r.inspection;const lines=r.report.lines;const limited=lines.filter(x=>x.status!=='ready').length;$('abcInfo').textContent=`已安排${lines.length}处句尾换气，${limited}处受配字密度限制；模型执行效果待试听。`;$('calibrationReport').href='/api/v1/assets/'+r.report_asset_id+'/download';$('calibrationReport').hidden=false;if(!$('prompt').value.includes(r.prompt_suffix))$('prompt').value+=' '+r.prompt_suffix;updateEngine();toast('换气已另存草稿；请下载记录核对，旧版本保留')});

$('yue2Mode').onchange=updateEngine;
$('loadLyricsDemo').onclick=()=>{const style=capabilities.yue2_presets?.lyrics_demo;if(!style)return toast('请刷新页面加载测试参数');$('prompt').value=style;$('bpm').value=88;$('duration').value=240;$('seed').value=42;$('performancePreset').value='custom';toast('已载入试听版风格、88 BPM提示与种子42；歌词保留')};
async function removeProject(id){const name=(await api('/projects')).find(p=>p.id===id)?.name||'';if(!confirm(`将“${name}”移入回收站？排队任务会取消，原稿和音频可恢复。`))return;await api('/projects/'+id,{method:'DELETE'});if(selected===id){selected=null;project=null;score=null;versionId=null;$('editor').hidden=true;$('empty').hidden=false;$('projectTitle').textContent='选择或创建一个项目'}await loadProjects();toast('项目已移入回收站')}
async function showTrash(){const rows=await api('/project-trash');$('trashList').replaceChildren();if(!rows.length)$('trashList').textContent='回收站为空';for(const p of rows){const row=document.createElement('div');row.className='trash-row';const label=document.createElement('span');label.textContent=p.name;const b=document.createElement('button');b.textContent='恢复';b.onclick=()=>run(async()=>{await api('/projects/'+p.id+'/restore',{method:'POST'});await loadProjects();await showTrash();toast('项目已恢复，取消的任务不会自动重启')});row.append(label,b);$('trashList').append(row)}if(!$('trashDialog').open)$('trashDialog').showModal()}
$('showTrash').onclick=()=>run(showTrash);$('closeTrash').onclick=()=>$('trashDialog').close();

let genreCatalog=[];
function genrePresentation(item){
  const artwork={lyrics_demo:['M2 12h3l2-7 3 14 3-12 3 9 2-4h4','THE SIGNATURE'],rock:['m8 16 8-8m-2-3 5 5M5 13c-5 5 1 11 6 6l2-3-5-5Z','GUITAR / ENERGY'],folk:['M15 3v9m-3-9h6M9 10c-4-1-7 3-5 6s1 5 5 5 7-4 6-7l-3-4M6 16h5','ACOUSTIC / WARM'],pop:['M12 2v20M2 12h20M5 5l14 14M5 19 19 5M9 4l6 16M4 9l16 6','MELODY / BRIGHT'],rnb:['M3 13c4-15 5 15 9 0s5 15 9 0M3 18h18','GROOVE / SOUL'],ballad:['M3 15c0-6 5-9 9-3 4-6 9-3 9 2 0 4-9 9-9 9S3 19 3 15Z','PIANO / EMOTION'],electronic:['M3 9h4v6h4V5h4v14h4V9h3','SYNTH / TEXTURE'],jazz:['M13 3h5v9c0 7-5 10-9 8l-4-3 4-4 4 2V3Zm-8 14-2 2M16 5h5','BRASS / SWING'],chinese:['M3 18h18M5 17V9h14v8M3 8l9-5 9 5M9 10v7m6-7v7','ORIENTAL / POETRY']};
  const [path,caption]=artwork[item.id]||artwork.pop;
  return `<span class="genre-art" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="${path}"/></svg></span><span class="genre-name">${escapeHtml(item.name)}</span><span class="genre-subtitle" aria-hidden="true">${caption}</span>`;
}
function selectGenre(id){document.querySelectorAll('[data-genre]').forEach(b=>{const active=b.dataset.genre===id;b.classList.toggle('active',active);b.setAttribute('aria-pressed',String(active))});const item=genreCatalog.find(x=>x.id===id);$('styleChoice').textContent=item?.name||'自定义';$('genreDescription').textContent=item?.description||'可自由编辑提示词，生成效果需试听确认。'}
async function loadGenrePresets(){const response=await fetch('/style-presets.json?v=024');if(!response.ok)throw Error('风格预设加载失败，请刷新页面');genreCatalog=await response.json();$('genrePresets').replaceChildren();for(const item of genreCatalog){const b=document.createElement('button');b.type='button';b.dataset.genre=item.id;b.innerHTML=genrePresentation(item);b.setAttribute('aria-label',item.name+'：'+item.description);b.setAttribute('aria-pressed','false');b.onclick=()=>{const byScore=$('engine').value==='yue2'&&!isPure();const bpm=byScore?Number($('bpm').value):item.bpm;$('prompt').value=item.prompt.replace(/\b\d+ BPM/g,`${bpm} BPM`);if(!byScore)$('bpm').value=item.bpm;$('performancePreset').value='custom';if(item.id==='lyrics_demo'){$('seed').value=42;$('duration').value=240}selectGenre(item.id)};$('genrePresets').append(b)}selectGenre(genreCatalog.find(x=>x.prompt===$('prompt').value)?.id)}

boot().catch(()=>{});

$('showJobTrash').onclick=()=>run(showJobTrash);$('closeJobTrash').onclick=()=>$('jobTrashDialog').close();

const loginMotionPreference=window.matchMedia('(prefers-reduced-motion: reduce)');
function setLoginMotion(paused,explicit=false){$('login').dataset.motion=paused?'paused':'running';if(explicit)$('login').dataset.motionOverride='true';$('toggleLoginMotion').setAttribute('aria-pressed',String(!paused));$('loginMotionLabel').textContent=paused?'开启动效':'暂停动效'}
setLoginMotion(loginMotionPreference.matches);
$('toggleLoginMotion').onclick=()=>setLoginMotion($('login').dataset.motion!=='paused',true);
loginMotionPreference.addEventListener('change',e=>{if(!$('login').dataset.motionOverride)setLoginMotion(e.matches)});
