(()=>{
  const $=id=>document.getElementById(id), base='/agent/plans';
  const make=(tag,text,cls='')=>{const el=document.createElement(tag);el.textContent=text;el.className=cls;return el};
  const labels={draft:'待确认',running:'执行中',partial:'部分完成',succeeded:'已完成',failed:'失败',canceled:'已停止',queued:'排队中',removed:'资产已移除',waiting:'待执行'};
  const examples={commerce:'一款釉面蓝色陶瓷杯，面向喜欢慢生活的上班族。晨光洒在桌面上。用一杯热茶开启今天。',
    film:'一辆黄色单车驶过海边小镇。清晨的海风吹动白色窗帘。单车停在灯塔下。',
    canvas:'设计一张独立音乐专辑封面，墨绿色山谷，银白月光，细腻胶片颗粒，留出唱片标题空间。'};
  let mode='commerce',ref=null,current=null,timer,settings,busy=false,dirty=false;
  const note=(s,bad=false)=>{$('message').textContent=s;$('message').className=bad?'error':''};
  async function api(path,data,method=data?'POST':'GET'){
    const opt={method,headers:{'X-Music-Client':'web'}};
    if(data instanceof FormData)opt.body=data;
    else if(data){opt.headers['Content-Type']='application/json';opt.body=JSON.stringify(data)}
    const r=await fetch('/api/v1'+path,opt);
    if(r.status===401){location.replace('/');throw Error('请先登录')}
    const v=await r.json();
    if(!r.ok)throw Error(typeof v.detail==='string'?v.detail:'输入内容或长度有误，请检查方案和参数');
    return v;
  }
  function action(fn){
    return async event=>{
      if(busy)return;
      busy=true;clearTimeout(timer);
      const btn=event?.currentTarget;
      if(btn)btn.disabled=true;
      try{await fn()}catch(e){note(e.message,true)}
      finally{busy=false;if(btn?.isConnected)btn.disabled=false;schedule()}
    }
  }
  function schedule(){
    clearTimeout(timer);
    if(current?.state==='running')timer=setTimeout(async()=>{
      const id=current.id;
      try{
        const next=await api(base+'/'+id);
        if(!busy&&current?.id===id){
          current=next;tasks();
          if(next.state!=='running'){note(next.error||labels[next.state],!!next.error);await recent()}
        }
      }catch(e){note(e.message,true)}
      schedule()
    },3000)
  }
  function setMode(value){
    mode=value;
    for(const b of $('modes').children){
      b.classList.toggle('on',b.dataset.mode===mode);b.setAttribute('aria-pressed',String(b.dataset.mode===mode))
    }
    $('count').hidden=mode==='canvas';
    $('brief').placeholder=current?'继续描述修改要求，生成一份新方案…':examples[mode];
    $('compose').textContent=current?'续改方案　↗':'生成方案　↗';
    hint()
  }
  function hint(){
    const type=$('provider').value;
    $('visionLabel').hidden=type!=='local'||!ref;
    $('hint').textContent=({commerce:'3 张商品图、详情长图和视频广告',film:'定妆图、分镜与短片',canvas:'画面提示词和可编辑画布'})[mode]+' · '+
      ({template:'按固定规则起草，不调用大模型。',cloud:'云端规划将发送文字和图片统计信息，不发送图片。',local:'使用管理员配置的本地接口。'})[type]
  }
  function reference(id){
    ref=id;$('thumb').hidden=$('clearImage').hidden=!id;
    if(id)$('thumb').src='/api/v1/video/references/'+id;
    else $('thumb').removeAttribute('src');
    hint()
  }
  async function recent(){
    const items=await api(base);
    $('history').replaceChildren();
    if(!items.length)$('history').append(make('p','尚无方案。生成后会自动保存在这里，随时可以继续。','meta'));
    for(const x of items){
      const b=make('button','',x.id===current?.id?'chosen':'');
      b.append(make('strong',x.title),make('span',labels[x.state]+' · '+new Date(x.updated*1000).toLocaleDateString(),'meta'));
      b.onclick=action(async()=>{if(canLeave())await open(await api(base+'/'+x.id))});
      $('history').append(b)
    }
  }
  const canLeave=()=>!dirty||confirm('放弃尚未保存的方案修改？');
  function area(value,max,placeholder){
    const el=make('textarea','');el.value=value;el.maxLength=max;el.placeholder=placeholder;el.setAttribute('aria-label',placeholder);return el
  }
  function addShot(s){
    const item=make('div','','shot'),head=make('div','','actions'),sec=make('input','');
    sec.type='number';sec.min=5;sec.max=15;sec.value=s.duration;sec.setAttribute('aria-label','时长');
    const del=make('button','删除');
    del.onclick=()=>{if($('shots').children.length===1)return note('至少保留一个镜头',true);item.remove();dirty=true;number()};
    head.append(make('b',''),sec,'秒',del);
    item.append(head,area(s.prompt,1400,'画面和运镜'),area(s.dialogue,120,'台词或旁白'));
    $('shots').append(item);number()
  }
  function number(){
    $('shots').querySelectorAll('b').forEach((b,i)=>b.textContent='镜头 '+(i+1));
    $('addShot').disabled=$('shots').children.length>=6
  }
  function editor(){
    const p=current.plan;
    for(const id of ['title','subject','style','concept','voice','resolution','music','seed'])$(id).value=p[id];
    $('outRatio').value=p.ratio;
    $('captions').value=p.captions?'yes':'no';
    $('analysis').textContent=[current.source,current.analysis,p.mode==='commerce'?'商品图固定 1:1，输出画幅用于视频。':''].filter(Boolean).join(' · ');
    $('images').replaceChildren();
    p.images.forEach((img,i)=>{
      const name=current.steps[i].label,field=make('label',name);
      field.append(area(img,1400,name));$('images').append(field)
    });
    $('film').hidden=!p.shots.length;
    $('shots').replaceChildren();p.shots.forEach(addShot);
    dirty=false;tasks()
  }
  function read(){
    const p={...current.plan};
    for(const id of ['title','subject','style','concept','voice','resolution','music'])p[id]=$(id).value.trim();
    p.seed=Number($('seed').value);p.captions=$('captions').value==='yes';p.ratio=$('outRatio').value;
    p.images=[...$('images').querySelectorAll('textarea')].map(el=>el.value.trim());
    p.shots=[...$('shots').children].map(row=>{
      const [a,b]=row.querySelectorAll('textarea');
      return {duration:Number(row.querySelector('input').value),prompt:a.value.trim(),dialogue:b.value.trim()}
    });
    return p
  }
  async function save(){
    if(!dirty)return;
    const edited=read();
    if(!edited.title||!edited.concept||!edited.subject||!edited.style||edited.images.some(v=>!v)||edited.shots.some(s=>!s.prompt))throw Error('请补齐标题、设定和每一步的提示词。');
    if(edited.shots.some(s=>!Number.isInteger(s.duration)||s.duration<5||s.duration>15))throw Error('镜头时长须为 5 到 15 秒的整数。');
    current=await api(base+'/'+current.id,{plan:edited,version:current.version},'PUT');
    dirty=false;tasks();await recent()
  }
  async function open(data){
    current=data;setMode(data.plan.mode);reference(data.plan.reference);
    $('brief').value='';$('ratio').value=data.plan.ratio;$('count').value=data.plan.shots.length||3;
    $('thread').hidden=false;$('thread').replaceChildren();
    const log=make('details','');
    log.append(make('summary','方案对话 · '+data.history.length+' 轮'));
    for(const turn of data.history)log.append(make('p','你　'+turn.request),make('p','助手　'+turn.answer));
    $('thread').append(log);
    $('plan').hidden=false;editor();
    note(data.error||'方案已保存，可逐项修改。',!!data.error);
    history.replaceState(null,'','?id='+data.id);await recent();
    $('plan').scrollIntoView({block:'start',behavior:'smooth'})
  }
  function tasks(){
    const running=current.state==='running';
    $('state').textContent=labels[current.state];
    $('fields').disabled=running;$('save').hidden=$('run').hidden=running;$('stop').hidden=!running;
    const box=$('tasks');
    const signature=current.steps.map(s=>[s.key,s.url||'',s.id||''].join()).join('|')+running;
    if(box.dataset.signature!==signature){
      box.dataset.signature=signature;box.replaceChildren();
      for(const s of current.steps){
        const item=make('div','','task'),bar=make('div','','actions');
        const btn=make('button',s.url?'重做':'执行');
        btn.onclick=action(()=>run(s.key));btn.hidden=running;
        bar.append(make('b',s.label),make('span',''));
        item.append(bar,make('progress',''));
        if(s.url){
          const a=make('a','下载');a.href=s.url+'?download=true';bar.append(a);
          const image=s.key.startsWith('image')||s.key==='detail',media=make(image?'img':'video','');
          if(image){media.alt=s.label;media.loading='lazy'}
          else{media.controls=true;media.preload='metadata'}
          media.src=s.url;item.append(media)
        }
        bar.append(btn);box.append(item)
      }
    }
    current.steps.forEach((s,i)=>{
      const item=box.children[i],progress=item.querySelector('progress');
      item.querySelector('span').textContent=s.error||((s.state==='running'?s.stage+' '+s.progress+'%':labels[s.state]));
      progress.hidden=!['queued','running'].includes(s.state);
      progress.max=100;progress.value=s.progress
    })
  }
  async function run(key){
    await save();
    const p=current.plan,target=current.steps.find(s=>s.key===key);
    $('cost').textContent=(target?'将执行「'+target.label+'」，并补齐缺失的前置素材。重做后需重新合成受影响的结果。':
      '方案包含 '+p.images.length+' 张生成图和 '+p.shots.length+' 个镜头，共 '+p.shots.reduce((n,s)=>n+s.duration,0)+' 秒。将复用已完成的步骤。')+' 本次执行将使用服务器资源。';
    const dialog=$('confirm');
    dialog.returnValue='';dialog.showModal();
    const yes=await new Promise(resolve=>dialog.onclose=()=>resolve(dialog.returnValue==='yes'));
    if(!yes)return;
    current=await api(base+'/'+current.id+'/run',{version:current.version,target:key});
    tasks();note('任务已提交，离开页面后仍会继续。');await recent()
  }
  $('fields').oninput=()=>dirty=true;
  $('fields').onchange=()=>dirty=true;
  $('addShot').onclick=()=>{addShot({prompt:'',dialogue:'',duration:5});dirty=true};
  $('save').onclick=action(async()=>{await save();note('方案已保存')});
  $('run').onclick=action(()=>run('all'));
  $('stop').onclick=action(async()=>{
    current=await api(base+'/'+current.id+'/cancel',{version:current.version});tasks();note('已请求停止后续任务');await recent()
  });
  $('canvas').onclick=action(async()=>{
    await save();
    const c=await api(base+'/'+current.id+'/canvas',{version:current.version});
    location.assign('/canvas.html?id='+c.id)
  });
  $('compose').onclick=action(async()=>{
    const request=$('brief').value.trim();if(!request&&!ref)throw Error('请输入需求或上传参考图');
    if(current)await save();
    const provider=$('provider').value;
    note('正在规划，暂不生成素材…');
    const p=await api(base,{mode,request:request||'以参考图中的主体为准，完整保留外观和材质',count:Number($('count').value),
      ratio:$('ratio').value,provider,reference:ref,previous:current?.id||null,vision:provider==='local'&&!!ref&&$('vision').checked});
    await open(p)
  });
  $('fresh').onclick=()=>{if(canLeave())location.assign('/agent.html')};
  $('example').onclick=()=>$('brief').value=examples[mode];
  $('provider').onchange=hint;
  $('file').onchange=action(async()=>{
    const file=$('file').files[0];if(!file)return;
    const data=new FormData();data.append('file',file);$('file').value='';
    reference((await api('/video/references',data)).id);note(current?'新参考图仅用于下一次规划。':'参考图已上传')
  });
  $('clearImage').onclick=()=>reference(null);
  for(const el of $('modes').children)el.onclick=()=>setMode(el.dataset.mode);
  for(let i=1;i<=6;i++)$('count').add(new Option(i+' 镜',i,false,i===3));
  const config='/lyrics-agent/settings';
  $('models').onclick=action(async()=>{
    settings=await api(config);$('model').value=settings.model;$('key').value='';$('clearKey').checked=false;
    $('configState').textContent=(settings.key_configured?'已保存云端密钥':'尚未设置密钥')+' · '+(settings.local_ready?'已配置本地接口':'本地接口待配置');
    $('settings').showModal()
  });
  $('close').onclick=()=>$('settings').close();
  $('apply').onclick=action(async()=>{
    try{
      settings=await api(config,{mode:settings.mode,model:$('model').value.trim(),api_key:$('key').value,clear_key:$('clearKey').checked},'PUT');
      $('key').value='';$('settings').close();note('设置已保存，规划时可选择对应模型。')
    }catch(e){$('configState').textContent=e.message}
  });
  $('logout').onclick=action(async()=>{await api('/logout',{});location.replace('/')});
  for(let i=0;i<42;i++){
    const path=document.createElementNS('http://www.w3.org/2000/svg','path');
    path.setAttribute('d','M0 '+(104+i)+' C140 '+(125-i*3)+' 156 '+(10+i*5)+' 273 '+(94+i*.8)+' S410 '+(6+i*4)+' 480 '+(35+i));
    path.setAttribute('fill','none');path.setAttribute('stroke','hsl('+(155+i)+',21%,'+(40+i*.75)+'%)');path.setAttribute('stroke-width','.95');
    $('wave').append(path)
  }
  setMode('commerce');
  action(async()=>{
    const me=await api('/me');$('account').textContent=me.username;$('modelStatus').textContent='创作助手';
    const tracks=await api('/asset-center?kind=music&limit=60');
    for(const a of tracks.items)if(a.available)$('music').add(new Option(a.name,a.id));
    const id=new URLSearchParams(location.search).get('id');
    if(id&&/^[a-f0-9]{32}$/.test(id))await open(await api(base+'/'+id));else await recent()
  })()
})();
