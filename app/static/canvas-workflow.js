/* Image-only typed workflow over the existing owner-scoped canvas and queue. */
window.CanvasWorkflow={create(options){
  const {api,node,notice,assetLibrary,preview}=FugueStudio,$=id=>document.getElementById(id),doc=options.doc;
  let pending=null,pendingTarget=null,pendingShot=null,pendingSourceShot=null,models=[],runs=new Map(),poll=null,assetOffset=0,assetSequence=0,busy=new Set(),wireDrag=null,wireMenu=null,suppressClick=false;
  const storyboardObservers=new Map();let lastViewZoom=null;
  const uid=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');
  const video=CanvasVideo.create({...options,uid});
  const concat=CanvasConcat.create({...options,uid});
  const motion=CanvasMotion.create({...options,uid});
  const director=CanvasDirector.create({...options,uid});
  const labels={director:'导演工作台',motion_finish:'白模转成片',spatial:'空间预演',note:'文字 / 故事',style:'项目画风',storyboard:'分镜脚本',image_generator:'图片生成',video_generator:'视频生成',video_concat:'片段拼接',image:'参考图片',video:'视频素材',audio:'音频素材'};
  async function videoApi(path,body){const r=await fetch('/api/v1/video'+path,{method:body?'POST':'GET',headers:{'X-Music-Client':'web',...(body?{'Content-Type':'application/json'}:{})},body:body?JSON.stringify(body):undefined});const v=await r.json();if(!r.ok)throw Error(typeof v.detail==='string'?v.detail:'任务请求失败');return v}
  function addNode(kind,point){
    if(doc().nodes.length>=100)throw Error('每张画布最多100个节点');options.remember();
    const item={id:uid(),kind,x:point?.x??150,y:point?.y??120,width:kind==='director'?1200:kind==='motion_finish'?460:kind==='video_concat'?520:kind==='video_generator'?520:kind==='storyboard'?1000:kind==='image_generator'?380:300,text:'',resource:null};
    if(kind==='image_generator')item.settings={model:'qwen-image',ratio:'16:9',resolution:'720P',seed:42};
    if(kind==='video_concat'){item.height=650;item.concat_assets=[];item.concat_order=[];item.concat_settings={ratio:'16:9',resolution:'720P',fps:30,audio:'keep'}}
    if(kind==='video_generator'){item.height=350;item.video_assets=[];item.video_settings={model:'minimax-h3-int8',mode:'reference',ratio:'16:9',resolution:'768P',duration:5,inherit_duration:true,seed:42}}
    if(kind==='director'){item.height=1050;item.shots=[];item.video_assets=[];item.video_settings={model:'minimax-h3-int8',mode:'reference',ratio:'16:9',resolution:'480P',duration:5,inherit_duration:true,seed:42}}
    if(kind==='storyboard'){item.shots=[];item.active_shot_id=null;item.height=600}
    doc().nodes.push(item);options.render();options.dirty();options.select(item.id);return item;
  }
  function addTemplate(){
    if(doc().nodes.length>97){notice('请至少保留3个节点空位');return}
    options.remember();const base=options.center(),x=base.x-450,y=base.y-200;
    const text={id:uid(),kind:'note',x,y,width:300,text:'描述你想生成的画面：主体、场景、动作、光线与构图。',resource:null};
    const style={id:uid(),kind:'style',x,y:y+310,width:300,text:'电影感，柔和自然光，色彩克制，细节清晰。',resource:null};
    const image={id:uid(),kind:'image_generator',x:x+470,y:y+90,width:380,text:'',resource:null,settings:{model:'qwen-image',ratio:'16:9',resolution:'720P',seed:42}};
    doc().nodes.push(text,style,image);doc().edges??=[];doc().edges.push({id:uid(),source:text.id,target:image.id},{id:uid(),source:style.id,target:image.id});
    options.render();options.dirty();options.select(image.id);$('workflowPanel').hidden=true;$('fitCanvas').click();notice('已创建图片工作流，修改文字和画风后点击“生成图片”');
  }
  function connect(source,target,targetShot=null,sourceShot=null){
    const a=doc().nodes.find(n=>n.id===source),b=doc().nodes.find(n=>n.id===target);
    if(a?.kind==='audio'||b?.kind==='audio'){notice('音频连接尚未接入当前工作流，请先使用视频片段拼接。');return}
    if(b?.kind==='spatial'){notice('空间预演请在三维工作室编辑；右侧输出可连接白模转成片节点。');return}
    if(!a||!b||!['director','note','style','storyboard','image','image_generator','video_generator','video_concat','video','spatial','motion_finish'].includes(b.kind)||!['director','note','style','storyboard','image','image_generator','video_generator','video_concat','video','spatial','motion_finish'].includes(a.kind)){notice('图片工作流支持文字、画风、图片与图片生成节点');return}
    if(a.kind==='director'){notice('请在导演工作台将选中结果送到片段拼接');return}
    if(b.kind==='director'&&!['note','style','storyboard','image','image_generator'].includes(a.kind)){notice('导演台接收分镜、文字、画风和图片');return}
    if(a.kind==='spatial'&&b.kind!=='motion_finish'||a.kind==='motion_finish'&&b.kind!=='video_concat'||b.kind==='motion_finish'&&!['spatial','note','style','image','image_generator'].includes(a.kind)){notice('白模转成片接收空间预演、文字和参考图；输出连接片段拼接');return}
    if(['video','video_generator','video_concat'].includes(a.kind)&&b.kind!=='video_concat'){notice('视频输出只能连接片段拼接节点');return}
    if(b.kind==='video_concat'&&!['video','video_generator','video_concat','motion_finish'].includes(a.kind)){notice('片段拼接只接收视频');return}
    if(sourceShot&&(a.kind!=='storyboard'||!a.shots?.some(s=>s.id===sourceShot)||b.kind!=='video_generator')){notice('镜头输出只连接视频生成节点');return}
    if(targetShot&&(b.kind!=='storyboard'||!b.shots?.some(s=>s.id===targetShot)||!['note','style','image','image_generator'].includes(a.kind))){notice('镜头参考只接收文字、画风或图片节点');return}
    if(source===target){notice('不能连接自己');return}
    const edges=doc().edges||[];if(edges.some(e=>e.source===source&&e.target===target&&(e.target_shot_id||null)===targetShot&&(e.source_shot_id||null)===sourceShot)){pending=null;pendingTarget=null;draw();return}
    const reach=id=>id===source||edges.some(e=>e.source===id&&reach(e.target));
    if(reach(target)){notice('不能创建循环连线');return}
    if(edges.length>=200){notice('每张画布最多200条连线');return}
    options.remember();doc().edges=[...edges,{id:uid(),source,target,...(targetShot?{target_shot_id:targetShot}:{}),...(sourceShot?{source_shot_id:sourceShot}:{})}];pending=null;pendingTarget=null;draw();options.dirty();concat.refreshAll();updateShotHover(-100,-100);notice('已连接；双击连线可移除');
  }
  function clearWire(){pending=null;pendingTarget=null;pendingShot=null;pendingSourceShot=null;wireDrag=null;updateShotHover(-100,-100);draw()}
  function port(card,item,input,shotId=null){
    const side=input?'input':'output',zone=node('span','workflow-port-zone zone-'+side);zone.setAttribute('aria-hidden','true');
    const p=node('button','workflow-port '+side,'＋');p.type='button';p.dataset[input?'inputNode':'outputNode']=item.id;p.setAttribute('aria-label',(input?'连接到':'从')+labels[item.kind]+'节点'+(input?'':'输出'));if(shotId){p.dataset[input?'targetShot':'sourceShot']=shotId;p.classList.add(input?'storyboard-shot-port':'storyboard-shot-output');p.setAttribute('aria-label',input?'连接到镜头 '+(item.shots.findIndex(s=>s.id===shotId)+1)+' 参考输入':'镜头 '+(item.shots.findIndex(s=>s.id===shotId)+1)+' 视频输出')}p.title=input?'输入连接点：点击后选择上游输出；连接时会检查节点类型':shotId?'点击创建本镜头的视频节点；也可拖到已有视频节点左侧':'点击后选择输入端，或拖拽到另一节点左侧加号';
    zone.onpointerenter=()=>card.classList.add('port-hover-'+side);zone.onpointerleave=e=>{if(e.relatedTarget!==p)card.classList.remove('port-hover-'+side)};
    p.onpointerenter=()=>card.classList.add('port-hover-'+side);p.onpointerleave=e=>{if(e.relatedTarget!==zone)card.classList.remove('port-hover-'+side)};
    p.onpointerdown=event=>{
      event.stopPropagation();if(event.button!==0||input)return;event.preventDefault();pending=item.id;pendingSourceShot=shotId;wireDrag={source:item.id,sourceShot:shotId,x:event.clientX,y:event.clientY,moved:false};options.select(item.id);draw();
    };
    p.onclick=event=>{event.stopPropagation();if(suppressClick){suppressClick=false;return}if(input){if(pending)connect(pending,item.id,shotId,pendingSourceShot);else{pendingTarget=item.id;pendingShot=shotId;draw();notice('点击上游节点右侧加号完成连接；Esc取消')}}else if(pendingTarget){connect(item.id,pendingTarget,pendingShot,shotId)}else if(shotId){clearWire();createVideo(item.id,shotId)}else{pending=item.id;pendingSourceShot=null;options.select(item.id);draw();notice('点击另一节点左侧加号完成连接；Esc取消')}};
    p.onkeydown=event=>{if(event.key==='Escape'){clearWire();event.stopPropagation()}};if(!shotId)card.append(zone);card.append(p);return p;
  }
  function decorate(card,item){
    card.dataset.kind=item.kind;
    card.addEventListener('pointermove',e=>{const r=card.getBoundingClientRect(),margin=16*doc().zoom;card.classList.toggle('port-hover-input',e.clientX-r.left<margin);card.classList.toggle('port-hover-output',r.right-e.clientX<margin)});card.addEventListener('pointerleave',()=>card.classList.remove('port-hover-input','port-hover-output'));
    const title=card.querySelector('.canvas-node-header>span');if(title)title.textContent=item.kind==='video_generator'?video.title(item.id):labels[item.kind]||title.textContent;
    if(['director','note','style','storyboard','image','image_generator','video_generator','video_concat','video','spatial','motion_finish','audio'].includes(item.kind)){if(item.kind!=='director')port(card,item,false);port(card,item,true)}
    if(item.kind==='storyboard'){installShotPorts(card,item);if(window.ResizeObserver){const observer=new ResizeObserver(()=>{positionShotPorts(card);draw()});for(const element of card.querySelectorAll('.storyboard-instructions,.storyboard-table,.storyboard-table-wrap'))observer.observe(element);storyboardObservers.set(card,observer)}card.addEventListener('pointerup',()=>{positionShotPorts(card);draw()});card.addEventListener('storyboard:rows',()=>{installShotPorts(card,item);draw()});card.addEventListener('canvas:geometry',()=>{positionShotPorts(card);draw()});card.querySelector('.storyboard-table-wrap')?.addEventListener('scroll',()=>{positionShotPorts(card);draw()})}
    if(item.kind==='image_generator')queueMicrotask(()=>refreshNode(item));
  }
  function positionShotPorts(card){
    const box=card.getBoundingClientRect(),wrap=card.querySelector('.storyboard-table-wrap'),r=wrap?.getBoundingClientRect(),z=doc().zoom,head=card.querySelector('thead')?.getBoundingClientRect().height||0;
    const instructions=card.querySelector('.storyboard-instructions')?.getBoundingClientRect(),global=card.querySelector('.workflow-port.input:not([data-target-shot])'),zone=card.querySelector('.zone-input');if(instructions&&global){const top=(instructions.top+instructions.height/2-box.top)/z;global.classList.add('storyboard-global-input');global.style.top=top+'px';global.title='整体故事与画风输入：用于分镜规划';if(zone){zone.classList.add('storyboard-global-input-zone');zone.style.top=top+'px';zone.style.height=instructions.height/z+'px'}}
    const output=card.querySelector('.workflow-port.output:not([data-source-shot])'),outputZone=card.querySelector('.zone-output');if(instructions&&output){const top=(instructions.top+instructions.height/2-box.top)/z;output.style.top=top+'px';output.title='整体分镜输出：使用当前选用镜头';if(outputZone){outputZone.classList.add('storyboard-global-input-zone');outputZone.style.top=top+'px';outputZone.style.height=instructions.height/z+'px'}}
    for(const p of card.querySelectorAll('.storyboard-shot-port,.storyboard-shot-output')){const row=[...card.querySelectorAll('tr[data-shot-id]')].find(row=>row.dataset.shotId===(p.dataset.targetShot||p.dataset.sourceShot)),b=row?.getBoundingClientRect(),y=b?b.top+b.height/2:0;p.hidden=!b||!r||y<r.top+head||y>r.bottom;p.style.top=(y-box.top)/z+'px'}
  }
  function installShotPorts(card,item){card.querySelectorAll('.storyboard-shot-port,.storyboard-shot-output').forEach(p=>p.remove());for(const shot of item.shots||[]){port(card,item,true,shot.id);port(card,item,false,shot.id)}positionShotPorts(card)}
  function closeWireMenu(){if(!wireMenu)return;wireMenu.remove();wireMenu=null}
  function removeEdge(id){if(!doc().edges.some(e=>e.id===id))return;options.remember();const edge=doc().edges.find(e=>e.id===id),target=doc().nodes.find(n=>n.id===edge?.target);doc().edges=doc().edges.filter(e=>e.id!==id);if(target?.kind==='video_concat')target.concat_order=(target.concat_order||[]).filter(k=>k!=='node:'+edge.source);closeWireMenu();draw();concat.refreshAll();options.dirty()}
  function insertOnEdge(id,kind,point){
    const index=doc().edges.findIndex(e=>e.id===id);if(index<0){closeWireMenu();return}
    if(doc().nodes.length>=100||doc().edges.length>=200){notice('节点或连线数量已达上限');closeWireMenu();return}
    const edge=doc().edges[index],item={id:uid(),kind,x:Math.max(-1000000,Math.min(1000000,point.x-150)),y:Math.max(-1000000,Math.min(1000000,point.y-70)),width:kind==='director'?1200:kind==='motion_finish'?460:kind==='video_concat'?520:kind==='video_generator'?520:kind==='storyboard'?1000:kind==='image_generator'?380:300,text:'',resource:null};
    if(kind==='image_generator')item.settings={model:'qwen-image',ratio:'16:9',resolution:'720P',seed:42};
    options.remember();doc().nodes.push(item);doc().edges.splice(index,1,{id:uid(),source:edge.source,target:item.id},{id:uid(),source:item.id,target:edge.target,...(edge.target_shot_id?{target_shot_id:edge.target_shot_id}:{})});closeWireMenu();pending=null;options.render();options.select(item.id);options.dirty();
    notice(kind==='image_generator'?'已插入图片生成节点。先生成此节点，再运行下游节点。':'已插入节点并衔接前后输入；可继续填写内容。');
  }
  function openWireMenu(event,edge){
    event.preventDefault();event.stopPropagation();closeWireMenu();const rect=options.plane.getBoundingClientRect(),zoom=doc().zoom,point={x:(event.clientX-rect.left)/zoom,y:(event.clientY-rect.top)/zoom};
    wireMenu=node('div','workflow-wire-menu');wireMenu.setAttribute('role','menu');wireMenu.setAttribute('aria-label','连接线操作');wireMenu.append(node('strong','','在线上添加节点'));
    for(const [kind,label] of (edge.source_shot_id?[]:[['note','Ｔ 文字节点'],['style','◉ 画风节点'],['storyboard','▤ 分镜脚本节点'],['image_generator','✧ 图片生成节点']])){const button=node('button','',label);button.type='button';button.setAttribute('role','menuitem');button.onclick=()=>insertOnEdge(edge.id,kind,point);wireMenu.append(button)}
    const hint=node('small','','新节点将自动衔接前后节点'),remove=node('button','wire-menu-delete','删除连接线');remove.type='button';remove.setAttribute('role','menuitem');remove.onclick=()=>removeEdge(edge.id);wireMenu.append(hint,remove);document.body.append(wireMenu);
    const box=wireMenu.getBoundingClientRect();wireMenu.style.left=Math.max(8,Math.min(event.clientX,innerWidth-box.width-8))+'px';wireMenu.style.top=Math.max(8,Math.min(event.clientY,innerHeight-box.height-8))+'px';wireMenu.querySelector('button').focus();
    wireMenu.onkeydown=e=>{const list=[...wireMenu.querySelectorAll('button')],index=list.indexOf(document.activeElement);if(e.key==='ArrowDown'||e.key==='ArrowUp'){e.preventDefault();list[(index+(e.key==='ArrowDown'?1:-1)+list.length)%list.length].focus()}if(e.key==='Escape'){e.preventDefault();closeWireMenu()}e.stopPropagation()};
  }
  function draw(){
    video.sync();director.sync();
    for(const [card,observer] of storyboardObservers)if(!card.isConnected){observer.disconnect();storyboardObservers.delete(card)}
    const plane=options.plane;let svg=plane.querySelector('.workflow-edges');
    if(!svg){svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('class','workflow-edges');svg.setAttribute('width','1');svg.setAttribute('height','1');plane.prepend(svg)}
    svg.replaceChildren();
    const make=(tag,cls)=>{const e=document.createElementNS(svg.namespaceURI,tag);e.setAttribute('class',cls);if(tag==='path'){e.setAttribute('fill','none');e.setAttribute('vector-effect','non-scaling-stroke')}return e};
    for(const edge of doc().edges||[]){
      const a=plane.querySelector(`[data-node-id="${edge.source}"]`),b=plane.querySelector(`[data-node-id="${edge.target}"]`),source=doc().nodes.find(n=>n.id===edge.source),target=doc().nodes.find(n=>n.id===edge.target);if(!a||!b||!source||!target)continue;
      const shotPort=edge.target_shot_id?[...b.querySelectorAll('.storyboard-shot-port')].find(p=>p.dataset.targetShot===edge.target_shot_id):null;if(edge.target_shot_id&&(!shotPort||shotPort.hidden))continue;const planeRect=plane.getBoundingClientRect(),targetPort=shotPort||(target.kind==='storyboard'?b.querySelector('.workflow-port.input:not([data-target-shot])'):null),portRect=targetPort?.getBoundingClientRect();const sourcePort=source.kind==='storyboard'?[...a.querySelectorAll('[data-output-node]')].find(p=>(p.dataset.sourceShot||null)===(edge.source_shot_id||null)):null;if(edge.source_shot_id&&(!sourcePort||sourcePort.hidden))continue;const sourceRect=sourcePort?.getBoundingClientRect();const x=source.x+a.offsetWidth+1,y=sourceRect?(sourceRect.top+sourceRect.height/2-planeRect.top)/doc().zoom:source.y+a.offsetHeight/2,tx=target.x-1,ty=portRect?(portRect.top+portRect.height/2-planeRect.top)/doc().zoom:target.y+b.offsetHeight/2,d=Math.max(70,Math.abs(tx-x)*.45),curve=`M${x} ${y} C${x+d} ${y},${tx-d} ${ty},${tx} ${ty}`;
      const group=make('g','workflow-wire'),path=make('path','workflow-edge'),hit=make('path','workflow-edge-hit'),flow=make('g','workflow-edge-flow');group.dataset.wireId=edge.id;
      for(const p of [path,hit])p.setAttribute('d',curve);
      // Overlapping, low-opacity slices taper along arc length, including vertical wires.
      // All slices share the same fine stroke: no glowing dots or thick end caps.
      for(let i=0;i<16;i++){const piece=make('path','workflow-edge-stream-piece');piece.setAttribute('d',curve);piece.setAttribute('pathLength','100');piece.style.setProperty('--stream-phase',String(-i*.7)+'px');piece.style.opacity=String(Math.pow(Math.sin(Math.PI*(i+.5)/16),1.6)*.74);flow.append(piece)}path.setAttribute('data-edge-id',edge.id);path.setAttribute('tabindex','0');path.setAttribute('aria-label','连接线；右键添加节点或删除，Delete移除');
      group.onpointerdown=e=>e.stopPropagation();group.oncontextmenu=e=>openWireMenu(e,edge);group.ondblclick=e=>{e.stopPropagation();removeEdge(edge.id)};
      path.onkeydown=e=>{if(e.key==='Delete'||e.key==='Backspace'){e.preventDefault();removeEdge(edge.id)}else if(e.key==='ContextMenu'||(e.shiftKey&&e.key==='F10')){e.preventDefault();const box=path.getBoundingClientRect();openWireMenu({preventDefault(){},stopPropagation(){},clientX:box.x+box.width/2,clientY:box.y+box.height/2},edge)}};
      group.append(path,hit,flow);svg.append(group);
    }
    if(wireDrag?.moved){const from=doc().nodes.find(n=>n.id===wireDrag.source),card=plane.querySelector(`[data-node-id="${wireDrag.source}"]`);if(from&&card){const rect=plane.getBoundingClientRect(),sourcePort=from.kind==='storyboard'?[...card.querySelectorAll('[data-output-node]')].find(p=>(p.dataset.sourceShot||null)===(wireDrag.sourceShot||null)):null,sourceRect=sourcePort?.getBoundingClientRect(),x=from.x+card.offsetWidth,y=sourceRect?(sourceRect.top+sourceRect.height/2-rect.top)/doc().zoom:from.y+card.offsetHeight/2,tx=(wireDrag.clientX-rect.left)/doc().zoom,ty=(wireDrag.clientY-rect.top)/doc().zoom,d=Math.max(65,Math.abs(tx-x)*.45),path=make('path','workflow-wire-preview');path.setAttribute('d',`M${x} ${y} C${x+d} ${y},${tx-d} ${ty},${tx} ${ty}`);svg.append(path)}}
    plane.querySelectorAll('[data-output-node]').forEach(p=>p.classList.toggle('connecting',p.dataset.outputNode===pending&&(p.dataset.sourceShot||null)===pendingSourceShot));plane.querySelectorAll('[data-input-node]').forEach(p=>p.classList.toggle('connecting',p.dataset.inputNode===pendingTarget&&(p.dataset.targetShot||null)===pendingShot));
  }
  window.addEventListener('pointermove',event=>{updateShotHover(event.clientX,event.clientY);if(!wireDrag)return;if(Math.hypot(event.clientX-wireDrag.x,event.clientY-wireDrag.y)>4)wireDrag.moved=true;wireDrag.clientX=event.clientX;wireDrag.clientY=event.clientY;if(wireDrag.moved){const target=document.elementFromPoint(event.clientX,event.clientY)?.closest('.canvas-node');planeClearDrop();if(target&&target.dataset.nodeId!==wireDrag.source)target.classList.add('workflow-drop-target');draw()}});
  function updateShotHover(x,y){
    for(const card of options.plane.querySelectorAll('[data-kind=storyboard]')){
      const rect=card.getBoundingClientRect();
      for(const [selector,side] of [['.storyboard-shot-port','input'],['.storyboard-shot-output','output']]){
        const near=(side==='output'||pending||wireDrag)&&Math.abs(x-(side==='input'?rect.left:rect.right))<=18;
        const probe=near?document.elementFromPoint(Math.max(0,Math.min(innerWidth-1,side==='input'?rect.left+2:rect.right-2)),y)?.closest('.canvas-node'):null;
        for(const p of card.querySelectorAll(selector)){if(!near||probe!==card){p.classList.remove('is-port-visible');continue}const row=[...card.querySelectorAll('tr[data-shot-id]')].find(r=>r.dataset.shotId===(p.dataset.targetShot||p.dataset.sourceShot)),r=row?.getBoundingClientRect();p.classList.toggle('is-port-visible',Boolean(!p.hidden&&r&&y>=r.top&&y<=r.bottom))}
      }
    }
  }
  function planeClearDrop(){options.plane.querySelectorAll('.workflow-drop-target').forEach(c=>c.classList.remove('workflow-drop-target'))}
  window.addEventListener('pointerup',event=>{if(!wireDrag)return;const drag=wireDrag;wireDrag=null;planeClearDrop();if(drag.moved){const hit=document.elementFromPoint(event.clientX,event.clientY),target=hit?.closest('[data-input-node]')||hit?.closest('.zone-input')?.parentElement.querySelector('[data-input-node]');if(target)connect(drag.source,target.dataset.inputNode,target.dataset.targetShot||null,drag.sourceShot||null);else clearWire();suppressClick=true;setTimeout(()=>{suppressClick=false},0)}draw()});
  window.addEventListener('pointercancel',()=>{if(wireDrag){clearWire();planeClearDrop()}});
  document.addEventListener('pointerdown',event=>{if(wireMenu&&!wireMenu.contains(event.target))closeWireMenu()});
  window.addEventListener('resize',closeWireMenu);window.addEventListener('wheel',closeWireMenu,{passive:true});
  function field(label,control){const wrap=node('label','workflow-field',label);wrap.append(control);return wrap}
  function renderNode(card,item){
    if(item.kind==='director'){director.render(card,item);return}
    if(item.kind==='motion_finish'){motion.render(card,item);return}
    if(item.kind==='spatial'){CanvasSpatial.render(card,item,options);return}
    if(item.kind==='storyboard'){CanvasStoryboard.render(card,item,{...options,createVideo});return}
    if(item.kind==='video_concat'){concat.render(card,item);return}
    if(item.kind==='video_generator'){video.render(card,item);return}
    if(item.kind==='style'){
      const body=node('div','workflow-node-body'),preset=CanvasStyles.find(item.text),picker=node('button','workflow-style-picker');picker.type='button';picker.setAttribute('aria-label','选择画风');
      const cover=node('span','workflow-palette-icon');cover.setAttribute('aria-hidden','true');const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('fill','none');svg.innerHTML='<path d="M20.5 11.5c0-5-4.1-8.5-9-8.5A8.5 8.5 0 0 0 3 11.5c0 4.5 3.4 8.5 7.8 8.5 1.5 0 2-1 1.5-2.1-.6-1.4.3-2.9 1.9-2.9h2.3c2.3 0 4-1.3 4-3.5Z"/><circle cx="7.3" cy="10" r=".8"/><circle cx="10" cy="6.9" r=".8"/><circle cx="14.1" cy="7" r=".8"/><circle cx="17" cy="10" r=".8"/>';cover.append(svg);
      const label=node('span','',preset?.name||'选择画风');label.append(node('small','',preset?'查看图鉴 · 更换画风':item.text?'自定义风格 · 浏览18种预设':'18种预设 · 找到视觉灵感'));picker.append(cover,label,node('b','','↗'));
      const text=node('textarea','canvas-note-text workflow-style-text');text.value=item.text;text.maxLength=6000;text.setAttribute('aria-label','画风描述');text.onfocus=()=>{options.select(item.id);options.remember()};text.oninput=()=>{item.text=text.value;const selected=CanvasStyles.find(item.text);label.firstChild.textContent=selected?.name||'自定义画风';label.querySelector('small').textContent='查看图鉴 · 更换画风';options.dirty()};
      picker.onclick=()=>{options.select(item.id);CanvasStyles.open({current:item.text,onApply:value=>{const target=doc().nodes.find(n=>n.id===item.id&&n.kind==='style');if(!target){notice('画风节点已移除，请重新添加');return}if(target.text!==value){options.remember();target.text=value;options.render();options.dirty()}notice('画风已应用；连接的图片节点会在下次生成时使用。')},onClose:()=>options.plane.querySelector(`[data-node-id="${item.id}"] .workflow-style-picker`)?.focus()})};
      body.append(picker,text,node('p','workflow-style-hint','可继续编辑提示词。应用画风不会自动启动生成。'));card.append(body);return;
    }
    const body=node('div','workflow-generator'),settings=item.settings??={model:'qwen-image',ratio:'16:9',resolution:'720P',seed:42};
    const text=node('textarea','workflow-prompt');text.value=item.text;text.maxLength=6000;text.placeholder='补充描述（可选）；左侧连线会合并文字和画风。';text.setAttribute('aria-label','图片补充描述');text.onfocus=()=>{options.select(item.id);options.remember()};text.oninput=()=>{item.text=text.value;options.dirty()};body.append(text);
    const model=node('select'),ratio=node('select'),resolution=node('select'),seed=node('input');model.setAttribute('aria-label','图片模型');ratio.setAttribute('aria-label','图片比例');resolution.setAttribute('aria-label','图片清晰度');seed.setAttribute('aria-label','图片种子');
    for(const m of (models.length?models:[{id:'qwen-image',name:'Qwen Image'},{id:'minimax-h3-image',name:'MiniMax H3 Image'}]))model.add(new Option(m.name,m.id));model.value=settings.model;
    ['21:9','16:9','4:3','1:1','3:4','9:16'].forEach(r=>ratio.add(new Option(r,r)));ratio.value=settings.ratio;
    function resolutions(){resolution.replaceChildren();const choices=models.find(m=>m.id===settings.model)?.resolutions||(settings.model==='qwen-image'?['480P','720P','1080P','2K']:['1080P','2K','4K']);choices.forEach(r=>resolution.add(new Option(r,r)));if(!choices.includes(settings.resolution))settings.resolution=choices[0];resolution.value=settings.resolution}resolutions();
    model.onchange=()=>{options.remember();settings.model=model.value;settings.resolution=model.value==='qwen-image'?'720P':'1080P';resolutions();options.dirty()};ratio.onchange=()=>{options.remember();settings.ratio=ratio.value;options.dirty()};resolution.onchange=()=>{options.remember();settings.resolution=resolution.value;options.dirty()};seed.type='number';seed.min=0;seed.max=2147483647;seed.value=settings.seed;seed.onchange=()=>{const value=Number(seed.value);if(!Number.isInteger(value)||value<0||value>2147483647){seed.value=settings.seed;notice('种子须为0到2147483647的整数');return}options.remember();settings.seed=value;options.dirty()};
    const grid=node('div','workflow-settings');grid.append(field('图片模型',model),field('画面比例',ratio),field('清晰度',resolution),field('随机种子',seed));body.append(grid);
    const status=node('p','workflow-status','等待运行'),bar=node('progress','workflow-progress');status.setAttribute('role','status');bar.max=100;bar.value=0;
    const output=node('div','workflow-output'),run=node('button','studio-primary workflow-run','生成图片');run.type='button';run.onclick=()=>runNode(item.id).catch(e=>notice(e.message));body.append(status,bar,output,run,node('small','workflow-snapshot','连接输入会在提交时合并；只运行图片生成，不执行视频任务。'));card.append(body);
    refreshNode(item);
  }
  function refreshNode(item){
    const card=options.plane.querySelector(`[data-node-id="${item.id}"]`);if(!card)return;
    const run=runs.get(item.run_id),status=card.querySelector('.workflow-status'),button=card.querySelector('.workflow-run'),output=card.querySelector('.workflow-output'),bar=card.querySelector('progress');if(!button)return;
    const active=busy.has(item.id)||(run&&['queued','running'].includes(run.state));button.disabled=!!active;button.textContent=active?'正在生成…':item.resource?'重新生成图片':'生成图片';
    if(run){status.textContent=(run.stale?'输入已变化，结果属于旧输入。 ':'')+(run.error||run.stage||run.state);bar.value=run.progress||0;bar.hidden=!active}
    else{status.textContent=item.resource?'已有生成结果':'连接文字、画风和参考图后运行';bar.hidden=true}
    const asset=options.assets.get(item.resource);
    if(asset&&output.dataset.key!==asset.key){output.replaceChildren();output.dataset.key=asset.key;const image=node('img');image.src=asset.url;image.alt='生成图片';image.onload=draw;image.onclick=()=>preview(asset);const download=node('a','studio-quiet','下载图片 ↗');download.href=asset.url+'?download=true';output.append(image,download)}
  }
  async function updateRun(value){
    runs.set(value.id,value);const item=doc().nodes.find(n=>n.id===value.node_id&&n.run_id===value.id);
    if(item&&value.asset&&item.resource!==value.asset.key){options.remember();options.assets.set(value.asset.key,value.asset);item.resource=value.asset.key;options.dirty()}
    if(item)refreshNode(item);renderTasks();draw();
  }
  async function pollRuns(){
    if(!options.cid())return;
    for(const value of [...runs.values()].filter(r=>['queued','running'].includes(r.state))){try{await updateRun(await api('/canvases/'+options.cid()+'/image-runs/'+value.id))}catch(e){notice(e.message)}}
    if([...runs.values()].some(r=>['queued','running'].includes(r.state)))poll=setTimeout(pollRuns,2000);else poll=null;
  }
  async function runNode(id){
    if(busy.has(id))return;const item=doc().nodes.find(n=>n.id===id);if(!item)return;busy.add(id);refreshNode(item);
    try{
      await options.save();if(!options.isSaved())throw Error('请先完成画布保存，再运行');
      const value=await api('/canvases/'+options.cid()+'/image-runs',{method:'POST',body:{version:options.version(),node_id:id,request_id:uid()}});
      item.run_id=value.id;options.dirty();await options.save();await updateRun(value);if(!poll)poll=setTimeout(pollRuns,1200);
      notice('图片任务已提交，结果会显示在当前节点；关闭页面后任务仍继续。');
    }finally{busy.delete(id);refreshNode(item)}
  }
  function renderTasks(){
    const list=$('workflowTaskList');list.replaceChildren();if(!runs.size)list.append(node('p','workflow-empty','暂无画布图片任务。'));
    for(const r of [...runs.values()].reverse()){
      const row=node('article','workflow-task'),title=node('strong','',doc().nodes.find(n=>n.id===r.node_id)?.text.slice(0,25)||'图片生成');row.append(title,node('p','',r.error||r.stage));
      if(r.asset){const image=node('img');image.src=r.asset.url;image.alt='任务结果';image.onclick=()=>preview(r.asset);const use=node('button','studio-secondary','放入画布');use.onclick=()=>options.add('image',r.asset);row.append(image,use)}
      if(['queued','running'].includes(r.state)){const cancel=node('button','studio-quiet','取消任务');cancel.onclick=async()=>{try{await videoApi('/jobs/'+r.job_id+'/cancel',{});await pollRuns()}catch(e){notice(e.message)}};row.append(cancel)}list.append(row);
    }
  }
  function showPanel(tab){
    const panel=$('workflowPanel');panel.hidden=false;document.querySelectorAll('[data-workflow-tab]').forEach(b=>b.classList.toggle('active',b.dataset.workflowTab===tab));
    for(const name of ['nodes','assets','tasks'])$('workflow-'+name).hidden=name!==tab;
    if(tab==='assets')loadAssets();if(tab==='tasks')renderTasks();
  }
  async function loadAssets(){
    const sequence=++assetSequence,list=$('workflowAssetList');list.textContent='加载素材…';
    try{const result=await api('/assets?'+new URLSearchParams({kind:$('workflowAssetKind').value,q:$('workflowAssetSearch').value,offset:assetOffset,limit:12}));if(sequence!==assetSequence)return;list.replaceChildren();
      if(!result.items.length)list.append(node('p','workflow-empty','还没有素材。可以上传图片，或完成一次生成。'));
      for(const asset of result.items){const card=node('button','workflow-library-card');card.type='button';if(asset.kind!=='audio'){const img=node('img');img.src=asset.poster;img.alt=asset.name;img.loading='lazy';card.append(img)}else card.append(node('span','','♫'));card.append(node('span','',asset.name));card.onclick=()=>{options.add(asset.kind,asset);notice('素材已放入画布，原文件保留')};list.append(card)}
      $('workflowAssetPage').textContent=`${assetOffset+1}–${Math.min(assetOffset+12,result.total)} / ${result.total}`;$('workflowAssetPrev').disabled=assetOffset===0;$('workflowAssetNext').disabled=assetOffset+12>=result.total;
    }catch(e){list.textContent=e.message}
  }
  async function loaded(){
    doc().edges??=[];
    try{models=(await videoApi('/models')).models.filter(m=>m.kind==='image')}catch(e){notice('图片模型列表暂不可用，生成时将再次检查服务')}
    try{const result=await api('/canvases/'+options.cid()+'/image-runs');for(const r of result.items)runs.set(r.id,r);for(const item of doc().nodes.filter(n=>n.kind==='image_generator')){const latest=[...runs.values()].find(r=>r.node_id===item.id);if(!item.run_id&&latest){item.run_id=latest.id;options.dirty()}if(item.run_id&&runs.has(item.run_id))await updateRun(runs.get(item.run_id))}}catch(e){notice(e.message)}
    await video.loaded();await concat.loaded();await motion.loaded();await director.loaded();options.render();renderTasks();if([...runs.values()].some(r=>['queued','running'].includes(r.state)))poll=setTimeout(pollRuns,1500);
  }
  document.querySelectorAll('[data-workflow-tab]').forEach(b=>b.onclick=()=>showPanel(b.dataset.workflowTab));$('closeWorkflowPanel').onclick=()=>$('workflowPanel').hidden=true;
  document.querySelectorAll('[data-add-node]').forEach(b=>b.onclick=()=>{try{const p=options.center();addNode(b.dataset.addNode,{x:p.x-(b.dataset.addNode==='storyboard'?500:160),y:p.y-100})}catch(e){notice(e.message)}});
  $('addImageWorkflow').onclick=addTemplate;$('uploadCanvasImage').onclick=()=>$('canvasImageUpload').click();
  let searchTimer;$('workflowAssetSearch').oninput=()=>{clearTimeout(searchTimer);searchTimer=setTimeout(()=>{assetOffset=0;loadAssets()},250)};$('workflowAssetKind').onchange=()=>{assetOffset=0;loadAssets()};$('workflowAssetPrev').onclick=()=>{assetOffset=Math.max(0,assetOffset-12);loadAssets()};$('workflowAssetNext').onclick=()=>{assetOffset+=12;loadAssets()};
  options.plane.addEventListener('canvas:geometry',()=>draw());
  options.plane.addEventListener('canvas:view',()=>{if(lastViewZoom===doc().zoom)return;lastViewZoom=doc().zoom;options.plane.querySelectorAll('[data-kind=storyboard]').forEach(positionShotPorts);draw()});
  window.addEventListener('keydown',e=>{if(e.key==='Escape'){clearWire();closeWireMenu();planeClearDrop()}});
  function createVideo(boardId,shotId){
    const board=doc().nodes.find(n=>n.id===boardId),shot=board?.shots?.find(s=>s.id===shotId);if(!shot){notice('镜头不存在');return}
    const edge=(doc().edges||[]).find(e=>e.source===boardId&&e.source_shot_id===shotId&&doc().nodes.find(n=>n.id===e.target)?.kind==='video_generator');
    let item=edge&&doc().nodes.find(n=>n.id===edge.target);
    if(!item){if(doc().nodes.length>=100||(doc().edges||[]).length>=200){notice('画布节点或连线数量已达上限');return}let x=board.x+board.width+140,y=board.y;while(doc().nodes.some(n=>Math.abs(n.x-x)<500&&Math.abs(n.y-y)<350))y+=380;if(y>999000){notice('节点位置超出画布范围');return}options.remember();item={id:uid(),kind:'video_generator',x,y,width:520,height:350,text:'',resource:null,video_assets:[],video_settings:{model:'minimax-h3-int8',mode:'reference',ratio:'16:9',resolution:'768P',duration:Number.isInteger(shot.duration)&&shot.duration>=5&&shot.duration<=15?shot.duration:5,inherit_duration:true,seed:42}};doc().nodes.push(item);doc().edges??=[];doc().edges.push({id:uid(),source:boardId,source_shot_id:shotId,target:item.id});options.render();options.dirty()}
    options.select(item.id);$('workflowPanel').hidden=true;$('fitCanvas').click();video.open(item.id)
  }
  function focusNode(kind){
    let item=doc().nodes.find(n=>n.kind===kind);
    if(!item){
      const p=options.center(),anchor=doc().nodes.find(n=>n.kind==='style')||doc().nodes.find(n=>n.kind==='note');let point={x:p.x-150,y:p.y-100};
      if(anchor)point=kind==='image_generator'?{x:anchor.x+470,y:anchor.y+90}:{x:anchor.x,y:anchor.y+330};
      item=addNode(kind,point);if(['image_generator','storyboard'].includes(kind))for(const sourceKind of ['note','style']){const source=doc().nodes.find(n=>n.kind===sourceKind);if(source)connect(source.id,item.id)}
    }
    $('workflowPanel').hidden=true;const stage=$('canvasStage');doc().pan_x=stage.clientWidth/2-(item.x+item.width/2)*doc().zoom;doc().pan_y=stage.clientHeight/2-(item.y+170)*doc().zoom;options.render();options.select(item.id);options.dirty();
    const card=options.plane.querySelector(`[data-node-id="${item.id}"]`);if(kind==='style')card.querySelector('.workflow-style-picker').click();else if(kind==='video_generator')video.open(item.id);else card.querySelector('textarea')?.focus();
  }
  return {decorate,renderNode,draw,loaded,focusNode,showAssets:()=>showPanel('assets')};
}};
