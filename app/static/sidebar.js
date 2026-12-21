/* Shared navigation behavior for music and video. */
(()=>{
  const sidebar=document.querySelector('.fugue-sidebar');if(!sidebar)return;
  const commerce=document.createElement('a');
  commerce.className='studio-nav workspace-switch';
  commerce.href='/commerce.html';commerce.title='电商创作';
  commerce.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16l1 14H3L4 7Z M8 10V6a4 4 0 0 1 8 0v4"/></svg><span class="nav-text">电商创作</span>';
  sidebar.querySelector('[data-space="video"]').after(commerce);
  const agent=document.createElement('a');
  agent.className='studio-nav workspace-switch';
  agent.href='/agent.html';agent.title='创作助手';
  agent.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-9l-6 4v-4a2 2 0 0 1-1-2Z M8 10h8 M12 6v8"/></svg><span class="nav-text">创作助手</span>';
  commerce.after(agent);
  document.getElementById('modeAgent')?.addEventListener('click',event=>{
    event.stopImmediatePropagation();
    location.assign('/agent.html');
  },true);
  const history=location.pathname==='/video-history.html',video=location.pathname==='/video.html'||history||location.pathname==='/canvas.html'||location.pathname==='/assets.html';
  sidebar.querySelectorAll('[data-space]').forEach(link=>{const active=link.dataset.space===(video?'video':'music');link.classList.toggle('active',active);if(active)link.setAttribute('aria-current','page');else link.removeAttribute('aria-current')});
  if(history){sidebar.querySelector('[data-space="video"]').removeAttribute('aria-current');const link=sidebar.querySelector(new URLSearchParams(location.search).get('kind')==='image'?'a[href="/video-history.html?kind=image"]':'a[href="/video-history.html"]');link?.classList.add('active');link?.setAttribute('aria-current','page')}
  if(location.pathname==='/canvas.html'){sidebar.querySelector('[data-space="video"]').removeAttribute('aria-current');const link=sidebar.querySelector('a[href="/canvas.html"]');link?.classList.add('active');link?.setAttribute('aria-current','page')}
  if(location.pathname==='/assets.html'){sidebar.querySelectorAll('[data-space]').forEach(a=>{a.classList.remove('active');a.removeAttribute('aria-current')});const a=sidebar.querySelector(new URLSearchParams(location.search).get('trash')==='1'?'#assetTrashLink':'a[href="/assets.html"]');a.classList.add('active');a.setAttribute('aria-current','page')}
  if(['/digital-human.html','/commerce.html','/agent.html'].includes(location.pathname)){sidebar.querySelectorAll('.studio-nav').forEach(a=>{const active=a.getAttribute('href')===location.pathname;a.classList.toggle('active',active);if(active)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current')})}
  const toggle=document.getElementById('toggleSidebar');
  function apply(collapsed){document.body.dataset.sidebar=collapsed?'collapsed':'expanded';toggle.setAttribute('aria-expanded',String(!collapsed));toggle.setAttribute('aria-label',collapsed?'展开侧边栏':'收起侧边栏');toggle.title=collapsed?'展开侧边栏':'收起侧边栏'}
  try{apply(localStorage.getItem('fugue.sidebar')==='collapsed')}catch{apply(false)}
  toggle.onclick=()=>{const collapsed=document.body.dataset.sidebar!=='collapsed';apply(collapsed);try{localStorage.setItem('fugue.sidebar',collapsed?'collapsed':'expanded')}catch{}};
  if(video){const create=document.getElementById('newProject');if(create)create.onclick=()=>location.assign('/?new=music')}
})();
