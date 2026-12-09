/* Owner-scoped paginated history. No inference is started by opening a record. */
(()=>{
  const {api,node,active,status,metadata,viewer}=FugueVideo,$=id=>document.getElementById(id);
  let offset=0,total=0,sequence=0,poll=null,searchTimer=null,selected=null,busy=false,submitting=false;
  const limit=24;
  const kind=new URLSearchParams(location.search).get('kind')==='image'?'image':'video',label=kind==='image'?'图片':'视频';
  document.title='赋格 · '+label+'生成记录';document.querySelector('.history-heading h1').textContent=label+'生成记录';$('historyDialogTitle').textContent=label+'预览';$('historySearch').placeholder='搜索'+label+'描述';document.querySelectorAll('a[href="/video.html"]').forEach(link=>link.href=kind==='image'?'/video.html?mode=image':'/video.html');document.querySelector('.topbar>span').lastChild.textContent=' '+label+'生成记录';
  function notice(message){$('notice').textContent=message;$('notice').hidden=false;setTimeout(()=>$('notice').hidden=true,4500)}
  async function regenerate(job){if(submitting)return;submitting=true;try{const result=await api('/jobs/'+job.id+'/regenerate',{method:'POST'});location.assign('/video.html?job='+result.id)}catch(error){notice(error.message)}finally{submitting=false}}
  async function show(job){selected=job;viewer($('historyPreview'),job,{restore:item=>location.assign('/video.html?reuse='+item.id),regenerate,busy,cancel:async item=>{try{await api('/jobs/'+item.id+'/cancel',{method:'POST'});await load()}catch(error){notice(error.message)}}});if(!$('historyDialog').open)$('historyDialog').showModal()}
  async function load(){
    const version=++sequence;clearTimeout(poll);
    try{
      const [data,current]=await Promise.all([api('/history?'+new URLSearchParams({offset,limit,kind,q:$('historySearch').value,state:$('historyState').value})),api('/history?state=running&limit=1')]);
      if(version!==sequence)return;total=data.total;busy=current.total>0;
      if(offset>=total&&offset>0){offset=Math.max(0,Math.ceil(total/limit)-1)*limit;return load()}
      $('historyCount').textContent='共 '+total+' 条记录';$('historyPage').textContent=(Math.floor(offset/limit)+1)+' / '+Math.max(1,Math.ceil(total/limit));$('historyPrev').disabled=offset===0;$('historyNext').disabled=offset+limit>=total;
      const grid=$('historyGrid');grid.replaceChildren();
      if(!data.items.length)grid.append(node('p','history-empty',$('historySearch').value||$('historyState').value!=='all'?'没有匹配的记录，试试其他条件。':'还没有生成记录。从一句描述开始第一次创作吧。'));
      data.items.forEach(job=>{
        const card=node('article','history-card'),button=node('button'),thumb=node('div','history-thumb'),copy=node('div','history-card-copy');button.type='button';button.setAttribute('aria-label','预览：'+job.prompt);
        if(job.state==='succeeded'){const image=node('img');image.src='/api/v1/video/jobs/'+job.id+'/poster';image.loading='lazy';image.alt=job.kind==='image'?'生成图片预览':'生成视频的首帧预览';image.onerror=()=>{image.hidden=true};thumb.append(image)}
        thumb.append(node('span','',status(job)));copy.append(node('strong','',job.prompt),node('p','',metadata(job)),node('p','',new Date(job.created*1000).toLocaleString('zh-CN',{hour12:false})));button.append(thumb,copy);button.onclick=()=>show(job);card.append(button);grid.append(card);
      });
      if(selected&&$('historyDialog').open){const updated=data.items.find(job=>job.id===selected.id)||await api('/jobs/'+selected.id);if(version===sequence)show(updated)}
      if(busy)poll=setTimeout(load,6000);
    }catch(error){if(version!==sequence)return;$('historyCount').textContent=error.message;poll=setTimeout(load,10000)}
  }
  $('historySearch').oninput=()=>{clearTimeout(searchTimer);sequence++;searchTimer=setTimeout(()=>{offset=0;load()},300)};$('historyState').onchange=()=>{offset=0;load()};
  $('historyPrev').onclick=()=>{offset=Math.max(0,offset-limit);load()};$('historyNext').onclick=()=>{offset+=limit;load()};
  const dialog=$('historyDialog');$('historyClose').onclick=()=>dialog.close();dialog.addEventListener('close',()=>{$('historyPreview').querySelector('video')?.pause();selected=null});dialog.addEventListener('click',event=>{if(event.target===dialog){const rect=dialog.getBoundingClientRect();if(event.clientX<rect.left||event.clientX>rect.right||event.clientY<rect.top||event.clientY>rect.bottom)dialog.close()}});
  $('logout').onclick=async()=>{try{const response=await fetch('/api/v1/logout',{method:'POST',headers:{'X-Music-Client':'web'}});if(!response.ok)throw Error();location.replace('/')}catch{notice('退出失败，请稍后重试')}};
  (async()=>{try{const response=await fetch('/api/v1/me');if(response.status===401){location.replace('/?next=video');return}if(!response.ok)throw Error('无法确认登录状态');const me=await response.json();$('account').textContent=me.username+(me.role==='admin'?' · 管理员':'');$('modelStatus').textContent='音乐 · 视频创作空间';await load();
    try{const response=await fetch('/api/v1/projects');if(!response.ok)throw Error();const projects=await response.json();$('projects').replaceChildren();projects.forEach(project=>{const link=node('a','sidebar-project-link',project.name);link.href='/?project='+encodeURIComponent(project.id);link.title=project.name;$('projects').append(link)});if(!projects.length)$('projects').append(node('p','sidebar-project-empty','暂无音乐项目'))}catch{$('projects').replaceChildren(node('p','sidebar-project-empty','项目列表暂不可用'))}
  }catch(error){$('account').textContent='登录状态暂不可用';notice(error.message)}})();
})();
