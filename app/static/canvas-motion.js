/* Explicit depth preview and appearance bindings; no text-only fallback. */
window.CanvasMotion={create(o){
  const {api,node,notice,modal,assetLibrary}=FugueStudio,runs=new Map();let timer=null;const busy=new Set();
  const find=id=>o.doc().nodes.find(n=>n.id===id&&n.kind==='motion_finish'),button=(text,fn,cls='studio-secondary')=>{const b=node('button',cls,text);b.type='button';b.onclick=fn;return b};
  function source(n){return (o.doc().edges||[]).filter(e=>e.target===n.id).map(e=>o.doc().nodes.find(s=>s.id===e.source)).find(s=>s?.kind==='spatial')}
  function current(id,phase){return [...runs.values()].find(r=>r.node_id===id&&r.phase===phase)}
  function render(card,n){const body=node('div','motion-node-body'),status=node('p','motion-state'),progress=node('progress');progress.max=100;progress.hidden=true;card.dataset.motionId=n.id;const output=o.assets.get(n.resource);if(output){const video=node('video','motion-player');video.src=output.url;video.controls=true;video.preload='metadata';body.append(video);const link=node('a','studio-secondary','下载成片 MP4');link.href=output.url+'?download=true';body.append(link)}body.append(node('p','motion-intro','空间预演 + 运动控制 + 外观参考图\nH3 多模式引导 · Wan 相机轨迹'),status,progress,button('配置 / 白模转成片',()=>open(n.id),'studio-primary'));card.append(body);refresh(n.id)}
  function refresh(id){const card=o.plane.querySelector('[data-motion-id="'+id+'"]');if(!card)return;const jobs=[current(id,'motion_finish'),current(id,'motion_controls')],job=jobs.find(r=>r&&['queued','running'].includes(r.state))||jobs.find(Boolean);card.querySelector('.motion-state').textContent=job?(job.error||job.stage):source(find(id))?'已连接空间预演，打开配置生成控制预览':'请连接空间预演节点、提示词和参考图片';const progress=card.querySelector('progress');progress.hidden=!job||!['queued','running'].includes(job.state);progress.value=job?.progress||0}
  async function load(){const value=await api('/canvases/'+o.cid()+'/motion-runs');runs.clear();value.items.forEach(r=>runs.set(r.id,r));for(const n of o.doc().nodes.filter(n=>n.kind==='motion_finish')){const job=current(n.id,'motion_finish');if(job?.state==='succeeded'&&job.asset&&n.resource!==job.asset.key){o.assets.set(job.asset.key,job.asset);n.resource=job.asset.key;o.dirty();o.render()}refresh(n.id)}if([...runs.values()].some(r=>['queued','running'].includes(r.state))&&!timer)timer=setTimeout(poll,1500)}
  async function poll(){timer=null;try{await load();document.querySelectorAll('dialog[data-motion-panel]').forEach(d=>d.dispatchEvent(new Event('motion:update')))}catch(e){notice(e.message);timer=setTimeout(poll,5000)}}
  function panelUpdate(id){document.querySelectorAll('dialog[data-motion-panel]').forEach(d=>{if(d.dataset.motionPanel===id)d.dispatchEvent(new Event('motion:update'))})}
  function feedback(id,message,error=false){let shown=false;document.querySelectorAll('dialog[data-motion-panel]').forEach(d=>{if(d.dataset.motionPanel===id){d.dispatchEvent(new CustomEvent('motion:feedback',{detail:{message,error}}));shown=true}});if(!shown)notice(message)}
  async function submit(n,phase){if(busy.has(n.id))return;busy.add(n.id);panelUpdate(n.id);feedback(n.id,'正在保存并提交，请稍候…');try{await o.save();if(!o.isSaved())throw Error('请先保存画布');const body={version:o.version(),node_id:n.id,request_id:o.uid(),control_id:n.motion_control_id||current(n.id,'motion_controls')?.job_id||null};await api('/canvases/'+o.cid()+'/'+phase,{method:'POST',body});await load();feedback(n.id,phase==='motion-controls'?'深度控制任务已提交，下方会显示实时进度。':'成片任务已提交，关闭面板后仍会继续。')}catch(e){feedback(n.id,e.message,true)}finally{busy.delete(n.id);panelUpdate(n.id)}}
  async function open(id){const n=find(id);if(!n)return;try{await o.save();if(!o.isSaved())throw Error('请先保存画布');const upstream=source(n);if(!upstream)throw Error('请先将空间预演节点连接到白模转成片节点');const [spatial,cap]=await Promise.all([api('/canvases/'+o.cid()+'/spatial/'+upstream.id),api('/motion-capabilities')]);await load();const people=spatial.scene.objects.filter(a=>a.kind==='person');n.motion_settings??={strength:1,seed:42,depth_far:40};n.motion_refs??=[];
    const wired=(o.doc().edges||[]).filter(e=>e.target===id).map(e=>o.doc().nodes.find(s=>s.id===e.source)).filter(s=>['image','image_generator'].includes(s?.kind)&&s.resource);
    for(const item of wired)if(!n.motion_refs.some(r=>r.key===item.resource)){n.motion_refs.push({key:item.resource,role:'style',actor_id:null});o.dirty()}
    const {dialog,body}=modal('白模转成片',true);dialog.dataset.motionPanel=id;const intro=node('p','studio-modal-intro',`来源：${spatial.scene.title} · ${spatial.scene.duration}秒 · 来源${spatial.scene.resolution} · 输出 24 FPS\n使用已完成的白模场景生成控制预览，确认后生成成片。控制图与相机轨迹按白模时间轴导出，运镜和身份仍可能偏移。`);body.append(intro);
    if(!cap.ready)body.append(node('p','motion-warning','运动控制模型未就绪，不能提交普通视频任务代替。'));
    const label=node('label','motion-label','成片提示词'),text=node('textarea','motion-prompt');text.value=n.text;text.maxLength=6000;text.placeholder='描述人物、服装、真实场景与画风；动作和镜头由深度序列约束。';text.oninput=()=>{n.text=text.value;o.dirty()};label.append(text);body.append(label,node('p','motion-intro','连接的文字与画风节点也会加入提示词。此处不需要@编号；下方按人物ID选择参考图用途。'));
    const quality=node('select'),settings=n.motion_settings;
    const modes={depth:'深度',pose:'骨骼姿态',canny:'轮廓边缘',lines:'建筑线条',duo:'深度 + 骨骼（实验）',camera:'Wan 2.1 · 相机轨迹'};
    const mode=node('select'),modeLabel=node('label','','控制模式 '),hint=node('p','motion-intro');
    for(const [k,v] of Object.entries(modes))mode.add(new Option(k==='camera'?v:'H3 · '+v,k));
    mode.value=settings.mode||'depth';modeLabel.append(mode);body.append(modeLabel,hint);
    mode.onchange=()=>{settings.mode=mode.value;o.dirty();update()};
    const outputQuality=()=>mode.value==='camera'?'480P':quality.value==='auto'?spatial.scene.resolution:quality.value;
    quality.add(new Option('跟随白模 · '+spatial.scene.resolution,'auto'));
    quality.add(new Option('720P · 高清，耗时和显存占用更高','720P'));
    quality.add(new Option('480P · 试片','480P'));
    quality.value=settings.quality||'auto';
    quality.onchange=()=>{settings.quality=quality.value;o.dirty();update()};
    const qualityLabel=node('label','','成片清晰度 ');qualityLabel.append(quality);body.append(qualityLabel);
    function sample(path,u){
      const t=u*(path.length-1),i=Math.floor(t),a=path[i],b=path[i+1]||a;
      return ['x','y','z'].map(k=>a[k]+(b[k]-a[k])*(t-i));
    }
    for(const actor of people){
      let nearest=Infinity,time=0;
      const frames=spatial.scene.duration*24;
      for(let f=0;f<frames;f++){
        const u=f/(frames-1),[x,y,z]=sample(spatial.scene.camera.path,u);
        const [a,b,c]=sample(actor.path?.length?actor.path:[actor.position],u);
        const d=Math.hypot(x-a,y-b-1.7*actor.size.y,z-c);
        if(d<nearest){nearest=d;time=f/24}
      }
      if(nearest<.85*Math.max(actor.size.x,actor.size.y,actor.size.z))
        body.append(node('p','motion-warning',time.toFixed(1)+' 秒附近镜头距「'+actor.name+'」头部中心约 '+nearest.toFixed(2)+' 米，可能遮挡场景。可在三维工作室选择「生成侧绕跟拍草案」。'));
    }
    const controls=node('div','motion-settings');for(const [key,title,min,max,step] of [['strength','运动约束强度',.1,2,.1],['depth_far','深度最远距离（米）',5,100,1],['seed','随机种子',0,2147483647,1]]){const l=node('label','',title),input=node('input');input.type='number';input.min=min;input.max=max;input.step=step;input.value=n.motion_settings[key];input.setAttribute('aria-label',title);input.onchange=()=>{n.motion_settings[key]=Math.max(min,Math.min(max,Number(input.value)||min));input.value=n.motion_settings[key];o.dirty();update()};l.append(input);controls.append(l)}body.append(controls,node('h3','','外观参考图'),node('p','motion-intro','建议将单人正脸近照设为「面部细节」，全身图设为「人物外观」，两张图选择同一人物。'));
    const refList=node('div','motion-ref-list');body.append(refList);
    function refs(){refList.replaceChildren();if(!n.motion_refs.length)refList.append(node('p','motion-warning','请添加至少一张外观参考图。'));n.motion_refs.forEach((r,index)=>{const row=node('div','motion-reference'),img=node('img');img.src='/api/v1/studio/assets/'+r.key.replace(':','/')+'/content';img.alt='外观参考 '+(index+1);img.onclick=()=>FugueStudio.preview({name:'参考图'+(index+1),kind:'image',url:img.src});const role=node('select');for(const [value,title] of [['character','人物外观'],['face','面部细节'],['environment','场景外观'],['style','画风']])role.add(new Option(title,value));role.value=r.role;role.setAttribute('aria-label','参考图'+(index+1)+'用途');const actor=node('select');actor.add(new Option('选择白模人物',''));people.forEach(p=>actor.add(new Option(p.name+' · '+p.id,p.id)));actor.value=r.actor_id||'';actor.hidden=!['face','character'].includes(r.role);actor.setAttribute('aria-label','参考图'+(index+1)+'绑定人物');role.onchange=()=>{r.role=role.value;r.actor_id=['face','character'].includes(r.role)?actor.value||null:null;actor.hidden=!['face','character'].includes(r.role);o.dirty()};actor.onchange=()=>{r.actor_id=actor.value||null;o.dirty()};const remove=button('移除',()=>{n.motion_refs.splice(index,1);o.doc().edges=(o.doc().edges||[]).filter(e=>!(e.target===id&&o.doc().nodes.find(s=>s.id===e.source)?.resource===r.key));o.dirty();o.render();refs()},'studio-quiet');row.append(img,role,actor,remove);refList.append(row)})}
    refs();body.append(button('＋ 从素材空间选择图片',()=>assetLibrary(asset=>{if(asset.kind!=='image'){notice('请选择图片');return}if(n.motion_refs.length>=8){notice('最多8张参考图');return}if(n.motion_refs.some(r=>r.key===asset.key)){notice('此图片已添加');return}n.motion_refs.push({key:asset.key,role:mode.value==='camera'?'environment':people.length===1?'character':'style',actor_id:mode.value!=='camera'&&people.length===1?people[0].id:null});o.dirty();refs()})));
    body.append(button('＋ 添加场景参考图',()=>assetLibrary(asset=>{
      if(asset.kind!=='image'||n.motion_refs.length>=8||n.motion_refs.some(r=>r.key===asset.key)){feedback(id,'请选择未添加的图片，最多 8 张',true);return}
      n.motion_refs.push({key:asset.key,role:'environment',actor_id:null});o.dirty();refs()
    })));
    const compare=node('div','motion-links');
    const sync=button('同步播放对照',()=>{
      for(const v of compare.querySelectorAll('video')){v.currentTime=0;v.muted=true;v.play().catch(()=>feedback(id,'请等待视频加载后重试',true))}
    });
    const feedbackBox=node('p','motion-feedback');feedbackBox.hidden=true;feedbackBox.setAttribute('role','status');feedbackBox.setAttribute('aria-live','polite');dialog.addEventListener('motion:feedback',e=>{feedbackBox.hidden=false;feedbackBox.textContent=e.detail.message;feedbackBox.dataset.error=String(e.detail.error);if(e.detail.error)feedbackBox.scrollIntoView({block:'nearest'})});
    const state=node('p','motion-status'),progress=node('progress');progress.max=100;progress.hidden=true;const preview=node('video','motion-player');preview.controls=true;preview.preload='metadata';preview.hidden=true;const links=node('div','motion-links'),actions=node('div','motion-actions'),prepare=button('① 生成控制预览',async()=>{await submit(n,'motion-controls');update()}),generate=button('② 生成成片',async()=>{await submit(n,'motion-finish');update()},'studio-primary'),cancel=button('取消当前任务',async()=>{try{const job=[current(id,'motion_finish'),current(id,'motion_controls')].find(r=>r&&['queued','running'].includes(r.state));if(job){const response=await fetch('/api/v1/video/jobs/'+job.job_id+'/cancel',{method:'POST',headers:{'X-Music-Client':'web'}});if(!response.ok)throw Error('取消失败');await load();update()}}catch(e){notice(e.message)}});
    actions.append(prepare,generate,cancel);body.append(node('h3','','控制预览与输出'),state,progress,preview,links,feedbackBox,actions,node('p','motion-intro','切换控制模式后请重新生成预览。修改清晰度、白模场景或深度最远距离后，需要重新生成控制预览。'));
    body.append(node('h3','','同条件成片对照'),node('p','motion-intro','保持场景、参考图、描述、种子和参数一致，切换控制模式分别生成。这里按最近完成的成片匹配同组版本。'),sync,compare);
    function update(){
      const wan=mode.value==='camera';
      for(const select of [mode,quality])select.style.cssText='padding:8px;border:1px solid #e7deee;border-radius:8px;color:#655770;background:white;max-width:100%';
      quality.disabled=wan;quality.value=wan?'480P':settings.quality||'auto';
      controls.children[0].hidden=wan;
      hint.textContent=({depth:'近亮远暗，适合空间与景别变化。',pose:'彩色关节和肢体连线，需有白模人物。',canny:'从深度图提取人物与物体边缘。',lines:'从建筑几何提取直线，忽略人物。',duo:'预览显示深度，ZIP 内另有骨骼图。两路控制可能互相干扰。',camera:cap.camera_ready?'仅使用一张场景图作为首帧。按相机轨迹生成 81 帧并匹配原时长，480P 输出。预览为机位示意，人物动作不受骨骼控制。':'相机模型尚未就绪。'})[mode.value];
      const results=[...runs.values()].filter(r=>r.node_id===id&&r.phase==='motion_finish'&&r.state==='succeeded'&&r.asset&&r.comparison);
      const grouped=results.filter(r=>r.comparison===results[0]?.comparison).slice(0,10);
      sync.hidden=grouped.length<2;
      const signature=grouped.map(r=>r.job_id).join(',');
      if(compare.dataset.signature!==signature){
      compare.dataset.signature=signature;
      compare.replaceChildren();
      for(const r of grouped){
        const tile=node('div'),vid=node('video','motion-player');vid.controls=true;vid.preload='metadata';vid.src=r.asset.url;vid.style.width='245px';
        tile.append(node('p','motion-intro',modes[r.mode]+' · 种子 '+r.seed),vid);compare.append(tile)
      }}
      const control=current(id,'motion_controls'),final=current(id,'motion_finish'),active=[final,control].find(r=>r&&['queued','running'].includes(r.state));state.textContent=active?(active.error||active.stage):final?(final.error||final.stage):control?(control.error||control.stage):'尚未生成控制图';progress.hidden=!active;progress.value=active?.progress||0;prepare.disabled=(wan&&!cap.camera_ready)||!cap.ready||!!active||busy.has(id);generate.disabled=(wan&&!cap.camera_ready)||!cap.ready||!!active||busy.has(id)||control?.state!=='succeeded';prepare.textContent=busy.has(id)?'正在提交…':'① 生成控制预览';cancel.hidden=!active;links.replaceChildren();
      if(control?.state==='succeeded'){
        if(control.mode!==mode.value||control.depth_version!==3||control.resolution!==outputQuality()||control.depth_far!==settings.depth_far||control.scene_version!==spatial.version){
          generate.disabled=true;
          if(!active)state.textContent='控制模式、参数或场景已变化，请重新生成控制预览';
        }
        if(n.motion_control_id!==control.job_id){n.motion_control_id=control.job_id;o.dirty()}const show=button('预览控制图',()=>{preview.src='/api/v1/video/jobs/'+control.job_id+'/output';preview.hidden=false}),zip=node('a','studio-secondary','下载控制序列 ZIP');zip.href='/api/v1/studio/motion-controls/'+control.job_id+'/download';links.append(show,zip)}
      if(final?.state==='succeeded'){const show=button('预览成片',()=>{preview.src='/api/v1/video/jobs/'+final.job_id+'/output';preview.hidden=false}),download=node('a','studio-secondary','下载成片 MP4');download.href='/api/v1/video/jobs/'+final.job_id+'/output?download=true';links.append(show,download)}
    }
    dialog.addEventListener('motion:update',update);dialog.addEventListener('close',()=>{o.save()});update();
  }catch(e){notice(e.message)}}
  async function loaded(){try{await load()}catch(e){notice(e.message)}}
  return {render,loaded,refresh,open};
}};
