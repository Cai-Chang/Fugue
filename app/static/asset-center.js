/* Generated assets belong to the signed-in account; trash is separate from job history. */
(()=>{
  const $=id=>document.getElementById(id),make=(tag,cls,text)=>{const e=document.createElement(tag);if(cls)e.className=cls;if(text!==undefined)e.textContent=text;return e};
  let kind='all',trash=new URLSearchParams(location.search).get('trash')==='1',offset=0,total=0,sequence=0;const limit=24;
  async function api(path='',options={}){const r=await fetch('/api/v1/asset-center'+path,{...options,headers:{'X-Music-Client':'web',...options.headers}});if(r.status===401){location.replace('/');throw Error('请先登录')}const data=await r.json();if(!r.ok)throw Error(typeof data.detail==='string'?data.detail:'操作失败，请稍后重试');return data}
  function notice(message){$('assetNotice').textContent=message;$('assetNotice').hidden=!message}
  function size(n){return n>=1048576?(n/1048576).toFixed(1)+' MB':Math.ceil(n/1024)+' KB'}
  async function change(item,action,button){
    const warning=action==='permanent'?'永久删除此资产及其下载缓存？此操作无法恢复。生成记录保留，已发布作品和分享快照需分别撤回。':action==='trash'?'将此资产移入回收站？可在资产回收站恢复。生成记录保留，画布中的原资产将暂时不可用。':null;
    if(warning&&!confirm(warning))return;button.disabled=true;
    const base='/'+item.source+'/'+item.id;
    try{await api(base+(action==='trash'?'':action==='restore'?'/restore':'/permanent'),{method:action==='restore'?'POST':'DELETE'});await load();notice(action==='restore'?'已恢复资产':action==='trash'?'已移入回收站':'已永久删除资产文件')}catch(e){notice(e.message);button.disabled=false}
  }
  function card(item){
    const e=make('article','asset-card'),media=make('div','asset-media'),label={music:'音乐',video:'视频',image:'图片'}[item.kind];
    if(!trash&&item.available){
      if(item.kind==='music'){media.append(make('span','asset-music-symbol','♫'));const a=make('audio');a.controls=true;a.preload='none';a.src=item.url;media.append(a)}
      else if(item.kind==='video'){const v=make('video');v.controls=true;v.preload='none';v.src=item.url;v.poster=item.poster;media.append(v)}
      else{const image=make('img');image.src=item.url;image.alt=item.name;image.loading='lazy';const preview=make('button','asset-image-preview');preview.type='button';preview.setAttribute('aria-label','预览 '+item.name);preview.append(image);preview.onclick=()=>{const img=make('img');img.src=item.url;img.alt=item.name;$('assetPreviewBody').replaceChildren(img);$('assetPreviewTitle').textContent=item.name;$('assetPreview').showModal()};media.append(preview)}
    }else media.append(make('span','asset-placeholder',trash?'已移入回收站':'文件不可用'));
    const body=make('div','asset-card-body'),badge=make('span','asset-kind',label),title=make('h2','',item.name),meta=make('p','asset-meta',new Date((trash?item.deleted:item.created)*1000).toLocaleString('zh-CN')+' · '+size(item.bytes)),actions=make('div','asset-actions');title.title=item.name;
    const button=(text,action,cls='')=>{const b=make('button',cls,text);b.type='button';b.onclick=()=>change(item,action,b);return b};
    const link=(text,url)=>{const a=make('a','asset-download',text);a.href=url;a.setAttribute('download','');return a};
    if(trash){const restore=button('恢复','restore');restore.disabled=!item.available;actions.append(restore,button('永久删除','permanent','asset-danger'))}
    else{if(item.available){if(item.mp3)actions.append(link('下载MP3',item.mp3));actions.append(link(item.kind==='music'?'下载原始音频':'下载'+label,item.download))}actions.append(button('移入回收站','trash','asset-danger'))}
    body.append(badge,title,meta,actions);e.append(media,body);return e;
  }
  async function load(){const request=++sequence;$('assetGrid').setAttribute('aria-busy','true');notice('');try{
    const params=new URLSearchParams({kind,trash:String(trash),q:$('assetSearch').value.trim(),offset:String(offset),limit:String(limit)}),data=await api('?'+params);
    if(request!==sequence)return;total=data.total;
    if(offset&&offset>=total){offset=Math.max(0,Math.floor((total-1)/limit)*limit);return load()}
    $('assetGrid').replaceChildren(...data.items.map(card));$('assetEmpty').hidden=!!data.items.length;$('assetEmpty').textContent=trash?'回收站为空，删除的资产会保留在这里。':'暂无符合条件的资产。完成音乐、视频或图片生成后会自动显示在这里。';
    document.querySelectorAll('[data-asset-kind]').forEach(b=>{const active=b.dataset.assetKind===kind;b.classList.toggle('active',active);b.setAttribute('aria-pressed',String(active));b.querySelector('small').textContent=data.counts[b.dataset.assetKind]||0});
    $('assetCount').textContent=total+' 项资产';$('assetPage').textContent=(Math.floor(offset/limit)+1)+' / '+Math.max(1,Math.ceil(total/limit));$('assetPrev').disabled=offset===0;$('assetNext').disabled=offset+limit>=total;
  }catch(e){if(request===sequence)notice(e.message)}finally{if(request===sequence)$('assetGrid').removeAttribute('aria-busy')}}
  document.querySelectorAll('[data-asset-kind]').forEach(b=>b.onclick=()=>{kind=b.dataset.assetKind;offset=0;load()});
  function syncTrashView(){
    $('assetTrash').setAttribute('aria-pressed',String(trash));$('assetTrash').textContent=trash?'返回我的资产':'回收站';$('assetTitle').textContent=trash?'资产回收站':'我的资产';
    for(const [selector,active] of [['#assetTrashLink',trash],['.fugue-sidebar a[href="/assets.html"]',!trash]]){const a=document.querySelector(selector);a.classList.toggle('active',active);if(active)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current')}
  }
  syncTrashView();
  $('assetTrash').onclick=()=>{trash=!trash;offset=0;history.replaceState(null,'',trash?'/assets.html?trash=1':'/assets.html');syncTrashView();load()};
  let timer;$('assetSearch').oninput=()=>{clearTimeout(timer);timer=setTimeout(()=>{offset=0;load()},250)};
  $('assetPrev').onclick=()=>{offset=Math.max(0,offset-limit);load()};$('assetNext').onclick=()=>{offset+=limit;load()};$('assetRefresh').onclick=()=>load();
  $('assetPreviewClose').onclick=()=>{$('assetPreview').close();$('assetPreviewBody').replaceChildren()};
  (async()=>{try{const r=await fetch('/api/v1/me');if(r.status===401){location.replace('/');return}if(!r.ok)throw Error('无法确认登录状态');const me=await r.json();$('account').textContent=me.username;$('modelStatus').textContent='我的创作资产';$('logout').onclick=async()=>{const r=await fetch('/api/v1/logout',{method:'POST',headers:{'X-Music-Client':'web'}});if(r.ok)location.replace('/');else notice('退出失败，请重试')};
    await load()
  }catch(e){notice(e.message)}})();
})();
