(()=>{
  const $=id=>document.getElementById(id);
  const {api,viewer,node,status,active,newSeed}=FugueVideo;
  const modes={
    main:['商品主图','01 / PRODUCT','让买家一眼看清商品的轮廓、颜色和材质。','1:1',['自然光影','纯白棚拍','柔灰极简']],
    scene:['场景图','02 / LIFESTYLE','把商品放进真实的日常，展示使用方式和比例。','3:4',['日光家居','户外自然','都市夜色']],
    poster:['宣传海报','03 / CAMPAIGN','用主标题和光影突出一个核心卖点。','3:4',['杂志大片','极简留白','鲜活撞色']],
    ad:['视频广告','04 / MOTION','全貌开场，细节特写，最后定格商品。','9:16',['电影光影','清新生活','科技展台']]
  };
  let mode='main',models=[],refs=[],selected='',busy=false,sending=false,timer,sequence=0;
  const isVideo=()=>mode==='ad';
  const model=()=>models.find(m=>m.id===(isVideo()?'minimax-h3-int8':mode==='poster'?'qwen-image':'minimax-h3-image'));
  function options(id,values,initial){
    $(id).replaceChildren(...values.map(v=>new Option(v,v)));
    if(values.includes(initial))$(id).value=initial;
  }
  function setMode(key){
    mode=key;
    const [name,category,brief,ratio,styles]=modes[key],amazon=$('platform').value==='亚马逊';
    document.querySelectorAll('[data-mode]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.mode===key));
    $('seconds').hidden=$('speed').hidden=!isVideo();
    $('headlineRow').hidden=key!=='poster';
    $('category').textContent=category;$('look').textContent=name;$('brief').textContent=brief;
    const white=amazon&&key==='main';
    options('style',white?['纯白棚拍']:styles);
    options('ratio',white?['1:1']:model()?.ratios||[ratio],amazon&&isVideo()?'16:9':ratio);
    options('quality',(model()?.resolutions||[]).filter(q=>q!=='4K'&&(!isVideo()||model().highres_ready||['480P','768P'].includes(q))),isVideo()?'768P':'2K');
    preview();update();
  }
  function compose(){
    const seconds=Number($('length').value),style=$('style').value;
    const prompt=[$('platform').value+'电商'+modes[mode][0]+'。'+style+'，专业商业摄影，真实的材质与准确的色彩。'];
    if(refs.length)prompt.push(refs.map((_,i)=>'@图'+(i+1)+'作为参考图').join('。')+'。以第一张商品为准，其余仅补充细节。保持形状、颜色、包装、标识和数量一致，不添加配件。');
    if($('copy').value.trim())prompt.push('商品与卖点：'+$('copy').value.trim());
    if(mode==='main')prompt.push('单一商品完整居中，主体占画幅约85%，边缘清晰不裁切。'+(style==='纯白棚拍'?'纯白背景，无道具、无边框、无拼图。':'克制的同色背景，自然接触阴影。'));
    if(mode==='scene')prompt.push('根据商品用途选择可信的使用场景，展示实际比例与使用方式，背景轻微虚化，道具不得遮挡商品。');
    if(mode==='poster')prompt.push('竖横构图适配画幅，主体突出，留出负空间。'+($('headline').value.trim()?'只排印主标题「'+$('headline').value.trim()+'」，逐字准确，避开商品。':'不添加文案。'));
    if(isVideo()){
      const a=Math.round(seconds*.3),b=Math.round(seconds*.75);
      prompt.push('0–'+a+'秒，展示完整商品与正面轮廓。'+a+'–'+b+'秒，'+$('move').value+'，微距展示最突出卖点、材质与结构。'+b+'–'+seconds+'秒，回到完整商品，稳定定格。保持光线和商品连续，避免拉伸、闪烁或切换款式，搭配轻柔器乐，无人声。');
    }
    if(mode!=='poster')prompt.push('不叠加文字、价格、角标或水印。');
    return prompt.join('\n');
  }
  function update(){
    $('prompt').textContent=compose();
    $('create').disabled=sending||busy||!model()?.ready;
    $('create').textContent=sending?'正在提交…':busy?'已有任务正在处理':!model()?.ready?'生成服务未就绪':'生成'+modes[mode][0]+'  ↗';
  }
  function preview(){
    selected='';document.querySelectorAll('#works button').forEach(b=>b.setAttribute('aria-pressed','false'));$('result').hidden=true;$('cover').hidden=false;
    $('result').replaceChildren();delete $('result').dataset.renderKey;
    $('cover').classList.toggle('source',!!refs.length);
    $('sample').src=refs[0]?.url||'/shop-sample.png';
    $('sample').alt=$('stamp').textContent=refs.length?'商品参考图':'风格示例';
  }
  function thumbnails(){
    document.querySelectorAll('.shot').forEach(n=>n.remove());
    refs.forEach((ref,i)=>{
      const tile=node('div','shot'),img=node('img'),remove=node('button','','×');
      img.src=ref.url;img.alt=ref.file.name;remove.type='button';remove.ariaLabel='移除图'+(i+1);
      remove.onclick=()=>{URL.revokeObjectURL(ref.url);refs.splice(i,1);thumbnails()};
      tile.append(img,node('span','','图'+(i+1)),remove);$('drop').before(tile);
    });
    $('drop').hidden=refs.length>=3;preview();update();
  }
  function add(files){
    if(sending)return;
    $('message').textContent='';
    for(const file of files){
      if(refs.length>=3){$('message').textContent='最多可添加 3 张商品图。';break}
      if(!['image/jpeg','image/png','image/webp'].includes(file.type)||file.size>30*1024*1024){$('message').textContent='请选择 30 MB 以内的 JPG、PNG 或 WebP 图片。';continue}
      refs.push({file,url:URL.createObjectURL(file)});
    }
    thumbnails();
  }
  async function upload(ref){
    if(!ref.id){
      const body=new FormData();body.append('file',ref.file);
      const r=await fetch('/api/v1/video/references',{method:'POST',headers:{'X-Music-Client':'web'},body});
      const data=await r.json();if(!r.ok)throw Error(data.detail||'上传失败');
      ref.id=data.id;
    }
    return ref.id;
  }
  function show(job){
    selected=job.id;$('cover').hidden=true;$('result').hidden=false;
    viewer($('result'),job,{busy,regenerate:item=>send(()=>api('/jobs/'+item.id+'/regenerate',{method:'POST'})),cancel:async item=>{
      try{await api('/jobs/'+item.id+'/cancel',{method:'POST'});await refresh()}catch(e){$('message').textContent=e.message}
    }});
    document.querySelectorAll('#works button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.id===selected));
  }
  async function refresh(initial=false){
    const n=++sequence;clearTimeout(timer);
    try{
      const [history,pending]=await Promise.all([api('/history?commerce=true&limit=16'),api('/history?state=running&limit=1')]);
      if(n!==sequence)return;
      busy=!!pending.total;
      const jobs=history.items.filter(j=>j.state!=='succeeded'||j.url);
      $('works').replaceChildren();
      for(const job of jobs){
        const btn=node('button'),thumb=job.url?node('img'):node('span','tile',status(job));
        if(job.url){thumb.src='/api/v1/video/jobs/'+job.id+'/poster';thumb.alt='';thumb.loading='lazy'}
        btn.dataset.id=job.id;btn.append(thumb,modes[job.commerce][0]+' · '+job.resolution);
        btn.onclick=()=>{show(job);$('result').scrollIntoView({block:'nearest'})};$('works').append(btn);
      }
      if(!jobs.length)$('works').textContent='生成的商品图和广告视频会显示在这里。';
      const current=jobs.find(j=>j.id===selected)||(initial&&jobs.find(active));
      if(current)show(current);else if(selected)preview();
      update();
      if(busy)timer=setTimeout(refresh,3000);
    }catch(e){$('message').textContent=e.message;timer=setTimeout(refresh,8000)}
  }
  async function send(submit){
    if(sending||busy)return;
    sending=true;update();$('message').textContent='';
    try{
      const result=await submit();selected=result.id;busy=true;
      await refresh();$('result').scrollIntoView({block:'nearest'});
    }catch(e){$('message').textContent=e.message;await refresh()}
    finally{sending=false;update()}
  }
  $('shopForm').onsubmit=e=>{
    e.preventDefault();
    if(!refs.length&&!$('copy').value.trim()){$('message').textContent='请先上传商品图或填写商品描述。';$('copy').focus();return}
    const files=[...refs],body={commerce:mode,white_studio:mode==='main'&&$('style').value==='纯白棚拍',model:model().id,kind:model().kind,prompt:compose(),ratio:$('ratio').value,resolution:$('quality').value,duration:isVideo()?Number($('length').value):5,seed:newSeed(),references:[]};
    send(async()=>{
      for(const ref of files)body.references.push({tag:'图'+(body.references.length+1),asset_id:await upload(ref)});
      return api('/jobs',{method:'POST',body});
    });
  };
  $('shopForm').oninput=update;$('platform').onchange=()=>setMode(mode);
  $('modes').onclick=e=>{if(e.target.dataset.mode)setMode(e.target.dataset.mode)};
  $('resetPreview').onclick=preview;
  $('drop').onclick=()=>$('upload').click();
  $('upload').onchange=e=>{add(e.target.files);e.target.value=''};
  $('drop').ondragover=e=>{e.preventDefault();$('drop').classList.add('over')};
  $('drop').ondragleave=()=>$('drop').classList.remove('over');
  $('drop').ondrop=e=>{e.preventDefault();$('drop').classList.remove('over');add(e.dataTransfer.files)};
  $('logout').onclick=async()=>{await fetch('/api/v1/logout',{method:'POST',headers:{'X-Music-Client':'web'}});location.replace('/')};
  (async()=>{
    try{
      const [me,services]=await Promise.all([fetch('/api/v1/me').then(r=>r.json()),api('/models')]);
      $('account').textContent=me.username;$('modelStatus').textContent='电商创作空间';
      models=services.models;setMode('main');await refresh(true);
    }catch(e){$('message').textContent=e.message}
  })();
})();
