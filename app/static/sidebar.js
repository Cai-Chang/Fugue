/* Shared navigation behavior for music and video. */
(()=>{
  const sidebar=document.querySelector('.fugue-sidebar');if(!sidebar)return;
  const video=location.pathname==='/video.html';
  sidebar.querySelectorAll('[data-space]').forEach(link=>{const active=link.dataset.space===(video?'video':'music');link.classList.toggle('active',active);if(active)link.setAttribute('aria-current','page');else link.removeAttribute('aria-current')});
  const toggle=document.getElementById('toggleSidebar');
  function apply(collapsed){document.body.dataset.sidebar=collapsed?'collapsed':'expanded';toggle.setAttribute('aria-expanded',String(!collapsed));toggle.setAttribute('aria-label',collapsed?'展开侧边栏':'收起侧边栏');toggle.title=collapsed?'展开侧边栏':'收起侧边栏'}
  try{apply(localStorage.getItem('fugue.sidebar')==='collapsed')}catch{apply(false)}
  toggle.onclick=()=>{const collapsed=document.body.dataset.sidebar!=='collapsed';apply(collapsed);try{localStorage.setItem('fugue.sidebar',collapsed?'collapsed':'expanded')}catch{}};
  if(video){document.getElementById('newProject').onclick=()=>location.assign('/?new=music');document.getElementById('showTrash').onclick=()=>location.assign('/?trash=1')}
})();
