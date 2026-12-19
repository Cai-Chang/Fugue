/* Shared result viewer; playing videos are never rebuilt by progress polling. */
window.FugueVideo=(()=>{
  const active=job=>['queued','running'].includes(job.state);
  const removed=job=>job.state==='succeeded'&&!job.url;
  const status=job=>removed(job)?'资产已移除':({queued:'排队中',running:'生成中',succeeded:'已完成',failed:'失败',canceled:'已取消'}[job.state]||job.state);
  async function api(path,options={}){const headers={'X-Music-Client':'web',...options.headers};if(options.body){headers['Content-Type']='application/json';options.body=JSON.stringify(options.body)}const response=await fetch('/api/v1/video'+path,{...options,headers});if(response.status===401){location.assign('/?next=video');throw Error('请重新登录')}const data=await response.json();if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:'请求失败');return data}
  function node(tag,className,text){const el=document.createElement(tag);if(className)el.className=className;if(text!==undefined)el.textContent=text;return el}
  const metadata=job=>`${job.ratio} · ${job.resolution}`+(job.kind==='image'?(job.width&&job.height?` · ${job.width}×${job.height}`:''):` · ${job.duration}秒`);
  function zoomImage(source){let dialog=document.getElementById('resultImageLightbox');if(!dialog){dialog=node('dialog','reference-lightbox');dialog.id='resultImageLightbox';dialog.setAttribute('aria-label','生成图片放大预览');const heading=node('div','reference-lightbox-heading'),title=node('strong','','生成图片'),close=node('button','','×');close.type='button';close.setAttribute('aria-label','关闭图片预览');close.onclick=()=>dialog.close();heading.append(title,close);dialog.append(heading,node('img'));dialog.addEventListener('click',event=>{if(event.target===dialog){const rect=dialog.getBoundingClientRect();if(event.clientX<rect.left||event.clientX>rect.right||event.clientY<rect.top||event.clientY>rect.bottom)dialog.close()}});document.body.append(dialog)}const image=dialog.querySelector('img');image.src=source;image.alt='生成图片放大预览';dialog.showModal()}
  function viewer(container,job,actions={}){
    const key=job.id+':'+job.state+':'+(job.url||'');
    if(container.dataset.renderKey===key){const label=container.querySelector('.result-state');if(label)label.textContent=job.stage+(active(job)&&job.progress?' · '+job.progress+'%':'');const progress=container.querySelector('progress');if(progress){if(job.progress)progress.value=job.progress;else progress.removeAttribute('value')}const rerun=container.querySelector('[data-result-rerun]');if(rerun)rerun.disabled=!!actions.busy;const resume=container.querySelector('[data-resume]');if(resume)resume.disabled=!!actions.busy;return}
    container.dataset.renderKey=key;container.replaceChildren();
    const stage=node('p','result-state',job.stage);stage.setAttribute('role','status');
    const media=node('div','result-media');
    if(job.state==='succeeded'&&!removed(job)){if(job.kind==='image'){const button=node('button','result-image'),image=node('img');button.type='button';button.setAttribute('aria-label','放大查看生成图片');image.src='/api/v1/video/jobs/'+job.id+'/output';image.alt='生成图片预览';button.append(image);button.onclick=()=>zoomImage(image.src);media.append(button)}else{const video=node('video');video.controls=true;video.preload='metadata';video.src='/api/v1/video/jobs/'+job.id+'/output';video.poster='/api/v1/video/jobs/'+job.id+'/poster';video.setAttribute('aria-label','生成视频预览');media.append(video)}}
    else{const placeholder=node('div','result-placeholder');placeholder.append(node('span','result-placeholder-icon',active(job)?'◌':'◇'),node('strong','',active(job)?'正在创造新的画面':status(job)),stage);if(active(job)){const progress=node('progress');progress.max=100;if(job.progress)progress.value=job.progress;progress.setAttribute('aria-label','视频生成进度');placeholder.append(progress)}if(job.error)placeholder.append(node('p','result-error',job.error));media.append(placeholder)}
    const description=node('details','result-description');description.append(node('summary','', '本版本的描述与参数'),node('p','result-prompt',job.prompt),node('p','result-metadata',`${job.model_name||(job.kind==='image'?job.model:'MiniMax H3 · INT8')} · ${metadata(job)} · 种子 ${job.seed??42}`));
    if(job.references?.length)description.append(node('p','result-metadata',job.references.map(ref=>'@'+ref.tag+' '+({first:'首帧',last:'尾帧',reference:'参考图'}[ref.role]||'参考图')).join(' · ')));
    const controls=node('div','result-actions');
    if(job.state==='succeeded'&&!removed(job)){const download=node('a','result-download',job.kind==='image'?'↓ 下载 PNG':'↓ 下载 MP4');download.href='/api/v1/video/jobs/'+job.id+'/output?download=true';controls.append(download)}
    if(window.FugueGallery&&job.state==='succeeded'&&!removed(job)){const publish=node('button','result-secondary result-publish','发布到灵感广场');publish.type='button';publish.onclick=()=>window.FugueGallery?.publish(job);controls.append(publish)}
    if(job.draft_ready){
      const download=node('a','result-download','↓ 下载 768P 原片');
      download.href='/api/v1/video/jobs/'+job.id+'/draft';controls.append(download);
      const resume=node('button','result-secondary','仅重试高清');
      resume.type='button';resume.disabled=!!actions.busy;resume.dataset.resume='true';
      resume.onclick=async()=>{
        resume.disabled=true;
        try{const result=await api('/jobs/'+job.id+'/resume-hd',{method:'POST'});location.assign('/video.html?job='+result.id)}
        catch(e){stage.textContent=e.message;resume.disabled=false}
      };
      controls.append(resume);
    }
    if(actions.restore){const restore=node('button','result-secondary','载入创作参数');restore.type='button';restore.onclick=()=>actions.restore(job);controls.append(restore)}
    if(!active(job)&&actions.regenerate){const rerun=node('button','result-primary','再生成一次');rerun.type='button';rerun.dataset.resultRerun='true';rerun.disabled=!!actions.busy;rerun.title='沿用此版本的描述、图片绑定与参数，换一个随机种子；保留原结果';rerun.onclick=()=>actions.regenerate(job);controls.append(rerun)}
    if(active(job)&&actions.cancel){const cancel=node('button','result-secondary','取消任务');cancel.type='button';cancel.onclick=()=>actions.cancel(job);controls.append(cancel)}
    container.append(media,controls,description);
    const history=document.getElementById('iterationHistoryLink');if(history)history.href=job.kind==='image'?'/video-history.html?kind=image':'/video-history.html';
  }
  function iteration({storageKey,onRestore,onRegenerate,onCancel}){
    const section=document.getElementById('videoResults'),strip=document.getElementById('videoVersions'),preview=document.getElementById('videoPreview');let ids=[],selected=null,cache=new Map(),revision=0,pending=null,busy=false;
    try{const stored=JSON.parse(sessionStorage.getItem(storageKey)||'[]');if(Array.isArray(stored))ids=stored.filter(id=>/^[a-f0-9]{32}$/.test(id)).slice(-5)}catch{}
    function persist(){try{sessionStorage.setItem(storageKey,JSON.stringify(ids))}catch{}}
    function add(id){if(!ids.includes(id))ids.push(id);ids=ids.slice(-5);persist()}
    function select(id,user=false){selected=id;if(user){revision++;pending=null}render()}
    function render(){const versions=ids.map(id=>cache.get(id)).filter(Boolean);section.hidden=!versions.length;if(!versions.length){preview.replaceChildren();delete preview.dataset.renderKey;strip.replaceChildren();selected=null;return;}if(!versions.some(job=>job.id===selected))selected=versions.findLast(active)?.id||versions.findLast(job=>job.state==='succeeded')?.id||versions.at(-1).id;strip.replaceChildren();versions.forEach((job,index)=>{const button=node('button','version-card');button.type='button';button.setAttribute('role','tab');button.setAttribute('aria-selected',String(job.id===selected));button.title=job.prompt;const thumb=node('span','version-thumb');if(job.state==='succeeded'&&!removed(job)){const image=node('img');image.src='/api/v1/video/jobs/'+job.id+'/poster';image.alt='版本'+(index+1)+'预览';image.onerror=()=>{image.hidden=true};thumb.append(image)}else thumb.textContent=active(job)?'◌':'◇';button.append(thumb,node('span','version-label','版本 '+(index+1)),node('small','version-state',status(job)));button.onclick=()=>select(job.id,true);strip.append(button)});const job=cache.get(selected);document.getElementById('selectedVersionLabel').textContent='版本 '+(versions.findIndex(item=>item.id===selected)+1)+' · '+status(job);viewer(preview,job,{restore:onRestore,regenerate:onRegenerate,cancel:onCancel,busy})}
    return {async refresh(jobs,isBusy){busy=isBusy;jobs.forEach(job=>cache.set(job.id,job));const current=new Set(jobs.map(job=>job.id));for(const id of [...ids]){if(!current.has(id)){try{cache.set(id,await api('/jobs/'+id))}catch{continue}}if(removed(cache.get(id))){ids=ids.filter(item=>item!==id);cache.delete(id);if(pending?.id===id)pending=null;persist()}}jobs.filter(active).reverse().forEach(job=>add(job.id));if(pending){const job=cache.get(pending.id),playing=preview.querySelector('video');if(job?.state==='succeeded'){if(pending.revision===revision&&(!playing||playing.paused))selected=job.id;pending=null}}render()},submitted(id){add(id);pending={id,revision};if(!selected)selected=id},async open(id){const job=await api('/jobs/'+id);if(removed(job))throw Error('该作品已移入回收站或已删除');cache.set(id,job);add(id);select(id,true);return job},reset(){ids=ids.filter(id=>cache.has(id)&&active(cache.get(id)));selected=null;pending=null;persist();render()}};
  }
  return {api,node,active,status,metadata,viewer,iteration,newSeed:()=>crypto.getRandomValues(new Uint32Array(1))[0]&0x7fffffff};
})();
