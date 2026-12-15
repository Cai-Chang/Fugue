import * as THREE from 'three';
import {OrbitControls} from 'three/addons/OrbitControls.js';
import {TransformControls} from 'three/addons/TransformControls.js';
const $=id=>document.getElementById(id),{api,node,notice}=FugueStudio,params=new URLSearchParams(location.search),cid=params.get('canvas'),nid=params.get('node');
const base='/canvases/'+encodeURIComponent(cid)+'/spatial/'+encodeURIComponent(nid);
let data,geometry,version=0,revision=0,saved=0,saving=null,saveTimer=null,conflict=false,undo=[],selection=null,time=0,playing=false,last=0,cameraMode=false,draft=null,draftRevision=0,job=null,pollTimer=null,ready=false,dragging=false;
const uid=()=>Array.from(crypto.getRandomValues(new Uint8Array(12)),x=>x.toString(16).padStart(2,'0')).join('');
const clone=value=>JSON.parse(JSON.stringify(value));
const world=new THREE.Scene();world.background=new THREE.Color('#e9e9ed');
const editorCamera=new THREE.PerspectiveCamera(45,1,.1,500);editorCamera.position.set(12,10,14);editorCamera.up.set(0,1,0);
const shotCamera=new THREE.PerspectiveCamera(45,16/9,.1,500);shotCamera.up.set(0,1,0);
let renderer,previewRenderer,orbit,gizmo,helper;
try{
  renderer=new THREE.WebGLRenderer({canvas:$('viewport'),antialias:true});previewRenderer=new THREE.WebGLRenderer({canvas:$('preview'),antialias:true});
  renderer.setPixelRatio(Math.min(devicePixelRatio,2));previewRenderer.setPixelRatio(Math.min(devicePixelRatio,2));
  orbit=new OrbitControls(editorCamera,$('viewport'));orbit.target.set(0,1,0);orbit.update();
  gizmo=new TransformControls(editorCamera,$('viewport'));helper=gizmo.getHelper();world.add(helper);
}catch(error){$('sceneError').hidden=false;$('sceneError').textContent='无法初始化三维视图，请启用浏览器硬件加速后刷新。';throw error}
world.add(new THREE.HemisphereLight(0xffffff,0x9c9da6,2.4));const light=new THREE.DirectionalLight(0xffffff,2);light.position.set(3,10,5);world.add(light);
const mat=new THREE.MeshStandardMaterial({color:0xd0d2d7,roughness:.85});
const ground=new THREE.Mesh(new THREE.BoxGeometry(60,.12,60),new THREE.MeshStandardMaterial({color:0xd9d9de,roughness:1}));ground.position.y=-.12;world.add(ground);
const grid=new THREE.GridHelper(60,60,0xb8b7c3,0xd0cfd8);grid.position.y=-.05;world.add(grid);
let actors=new Map(),markers=[],pathLines=[],frustum=new THREE.CameraHelper(shotCamera);world.add(frustum);
const actorRoot=new THREE.Group();world.add(actorRoot);const pathRoot=new THREE.Group();world.add(pathRoot);
const vec=p=>new THREE.Vector3(p.x,p.y,p.z),point=v=>({x:Math.max(-100,Math.min(100,v.x)),y:Math.max(0,Math.min(50,v.y)),z:Math.max(-100,Math.min(100,v.z))});
function remember(){undo.push(clone(data));undo=undo.slice(-30);$('undo').disabled=false}
function dirty(){revision++;$('saveState').textContent='待保存';clearTimeout(saveTimer);if(!conflict)saveTimer=setTimeout(save,1000)}
async function save(){clearTimeout(saveTimer);if(!ready||conflict||revision===saved)return;if(saving){await saving;if(revision!==saved&&!conflict)return save();return}const sent=revision,snapshot=clone(data);$('saveState').textContent='保存中…';saving=(async()=>{try{const result=await api(base,{method:'PUT',body:{version,scene:snapshot}});version=result.version;saved=sent;$('saveState').textContent=revision===saved?'已保存到服务器':'待保存';if(revision!==saved)saveTimer=setTimeout(save,500)}catch(e){conflict=e.message.includes('其他窗口');$('saveState').textContent=conflict?'版本冲突 · 导出后刷新':'保存失败 · 请重试';notice(e.message)}finally{saving=null}})();await saving}
function dispose(group){for(const item of [...group.children]){item.traverse(obj=>{obj.geometry?.dispose();if(obj.userData.ownMaterial)obj.material?.dispose()});group.remove(item)}}
function makeGeometry(part){if(part.shape==='sphere')return new THREE.SphereGeometry(1,16,8);if(part.shape==='cylinder')return new THREE.CylinderGeometry(1,1,1,20);return new THREE.BoxGeometry(1,1,1)}
function build(){gizmo.detach();dispose(actorRoot);actors=new Map();
  for(const object of data.objects){const root=new THREE.Group();root.userData.actorId=object.id;root.scale.copy(vec(object.size));const joints=[],bones=new Map();
    for(const part of geometry[object.kind]){let parent=root;if(part.joint){parent=new THREE.Group();parent.position.fromArray(part.joint);(bones.get(part.parent)||root).add(parent);bones.set(part.tag,parent);joints.push({tag:part.tag,group:parent})}const mesh=new THREE.Mesh(makeGeometry(part),mat);mesh.scale.fromArray(part.size);mesh.position.fromArray(part.at);parent.add(mesh)}actorRoot.add(root);actors.set(object.id,{root,joints})}
  list();buildPaths();updatePose();attach();
}
function lerp(points,u){if(points.length===1)return points[0];const t=Math.max(0,Math.min(1,u))*(points.length-1),i=Math.min(points.length-2,Math.floor(t)),f=t-i;return Object.fromEntries(['x','y','z'].map(k=>[k,points[i][k]*(1-f)+points[i+1][k]*f]))}
function updatePose(){if(!data)return;for(const actor of data.objects){const item=actors.get(actor.id),position=actor.path.length?lerp(actor.path,time):actor.position;item.root.position.copy(vec(position));let yaw=actor.yaw*Math.PI/180;
    if(actor.path.length>1){const a=lerp(actor.path,Math.max(0,time-.001)),b=lerp(actor.path,Math.min(1,time+.001));if(Math.abs(b.x-a.x)+Math.abs(b.z-a.z)>.00001)yaw+=Math.atan2(b.x-a.x,b.z-a.z)}
    if(actor.action==='turn')yaw+=time*Math.PI;item.root.rotation.y=yaw;const swing=actor.action==='walk'?Math.sin(time*data.duration*7)*.45:0;for(const j of item.joints){
      const t=j.tag,v=t.endsWith('L')?swing:-swing;
      j.group.rotation.x=t.startsWith('arm')?-v*.78:t.startsWith('leg')?v:t.startsWith('elbow')?-.23-Math.max(0,v)*.5:t.startsWith('knee')?Math.max(0,v)*.72:t.startsWith('foot')?-v-Math.max(0,v)*.72:0;
    }}
  const camera=data.camera;shotCamera.position.copy(vec(lerp(camera.path,time)));const target=vec(lerp(camera.targets,time));if(target.distanceTo(shotCamera.position)<.01)target.z-=1;shotCamera.lookAt(target);shotCamera.fov=camera.fov;shotCamera.aspect=Number(data.ratio.split(':')[0])/Number(data.ratio.split(':')[1]);shotCamera.updateProjectionMatrix();frustum.update();
  $('time').value=time;$('clock').textContent=(time*data.duration).toFixed(2)+' / '+data.duration+'秒';
}
function selectedActor(){return selection?.type==='object'?data.objects.find(o=>o.id===selection.id):null}
function sourcePath(type){if(type==='camera')return data.camera.path;if(type==='target')return data.camera.targets;return data.objects.find(o=>o.id===selection?.id)?.path||[]}
function buildPaths(){dispose(pathRoot);markers=[];pathLines=[];
  function path(points,type,id,color){if(points.length>1){const line=new THREE.Line(new THREE.BufferGeometry().setFromPoints(points.map(vec)),new THREE.LineBasicMaterial({color}));line.userData.ownMaterial=true;pathRoot.add(line);pathLines.push(line)}points.forEach((p,index)=>{const m=new THREE.Mesh(new THREE.SphereGeometry(.14,12,8),new THREE.MeshBasicMaterial({color}));m.position.copy(vec(p));m.userData={marker:{type,id,index},ownMaterial:true};markers.push(m);pathRoot.add(m)})}
  path(data.camera.path,'camera',null,0x9073aa);path(data.camera.targets,'target',null,0xc59e64);
  const actor=selectedActor();if(actor?.path.length)path(actor.path,'path',actor.id,0x669b8a);
}
function list(){const list=$('objectList');list.replaceChildren();for(const obj of data.objects){const button=node('button',selection?.id===obj.id?'selected':'',obj.name);button.onclick=()=>select({type:'object',id:obj.id});list.append(button)}}
function stop(){playing=false;$('play').textContent='▶ 播放';gizmo.enabled=true}
function select(next){stop();time=0;selection=next;updatePose();buildPaths();list();properties();attach()}
function attach(){gizmo.detach();if(!selection)return;if(selection.type==='object'){const actor=selectedActor();if(actor&&!actor.path.length)gizmo.attach(actors.get(actor.id).root)}else{const marker=markers.find(m=>{const s=m.userData.marker;return s.type===selection.type&&s.index===selection.index&&s.id===(selection.id||null)});if(marker){gizmo.setMode('translate');gizmo.showX=gizmo.showZ=true;gizmo.attach(marker)}}}
function vectors(container,value,onChange){const group=node('div','vector');for(const axis of ['x','y','z']){const label=node('label','',axis.toUpperCase()),input=node('input');input.type='number';input.step='.1';input.value=Number(value[axis]).toFixed(2);input.setAttribute('aria-label',axis.toUpperCase());input.onchange=()=>{const next=Number(input.value);if(!Number.isFinite(next))return;remember();value[axis]=next;onChange(value)};label.append(input);group.append(label)}container.append(group)}
function bounded(value,minimum=.1,maximum=40){for(const axis of ['x','y','z'])value[axis]=Math.max(minimum,Math.min(maximum,value[axis]));return value}
function paths(container,type,id){const points=type==='path'?data.objects.find(o=>o.id===id).path:sourcePath(type);points.forEach((p,index)=>{const row=node('div','path-row'),label=node('button',selection?.type===type&&selection.index===index?'selected':'','控制点 '+(index+1));label.onclick=()=>select({type,id,index});row.append(label);vectors(row,p,()=>{Object.assign(p,point(vec(p)));buildPaths();updatePose();attach();dirty()});const remove=node('button','danger','删除此点');remove.disabled=points.length<2;remove.onclick=()=>{remember();points.splice(index,1);selection={type,id,index:0};build();properties();dirty()};row.append(remove);container.append(row)});
  const add=node('button','','＋ 路径点');add.disabled=points.length>=12;add.onclick=()=>{remember();const last=points.at(-1)||{x:0,y:0,z:0};points.push({...last,x:Math.min(100,last.x+2)});build();properties();dirty()};container.append(add)
}
function properties(){const box=$('properties');box.replaceChildren();const obj=selectedActor();$('selectionTitle').textContent=obj?'物件属性':selection?.type==='path'?'人物路径':'镜头与路径';
  if(obj){const name=node('input');name.value=obj.name;name.maxLength=60;name.setAttribute('aria-label','物件名称');name.onchange=()=>{remember();obj.name=name.value.trim()||'未命名物件';list();dirty()};box.append(name,node('h3','','位置（米）'));vectors(box,obj.position,()=>{Object.assign(obj.position,point(vec(obj.position)));build();dirty()});box.append(node('h3','','尺寸 / 缩放'));vectors(box,obj.size,()=>{bounded(obj.size);build();dirty()});const yaw=node('input');yaw.type='number';yaw.min=-360;yaw.max=360;yaw.value=obj.yaw;yaw.setAttribute('aria-label','物件朝向');yaw.onchange=()=>{remember();obj.yaw=Math.max(-360,Math.min(360,Number(yaw.value)||0));build();dirty()};box.append(node('h3','','朝向（度）'),yaw);
    if(obj.kind==='person'){const action=node('select');for(const [value,label] of [['stand','站立'],['walk','行走'],['turn','转身']])action.add(new Option(label,value));action.value=obj.action;action.setAttribute('aria-label','人物动作');action.onchange=()=>{remember();obj.action=action.value;updatePose();dirty()};box.append(node('h3','','动作'),action)}
    box.append(node('h3','','移动路径'));if(obj.path.length)paths(box,'path',obj.id);else{const add=node('button','','创建两点移动路径');add.onclick=()=>{remember();obj.path=[clone(obj.position),{...obj.position,z:Math.min(100,obj.position.z+3)}];build();properties();dirty()};box.append(add)}if(obj.path.length){const clear=node('button','','清除移动路径');clear.onclick=()=>{remember();obj.position=clone(obj.path[0]);obj.path=[];build();properties();dirty()};box.append(clear)}
    const remove=node('button','danger','移除物件');remove.onclick=()=>{remember();data.objects=data.objects.filter(o=>o.id!==obj.id);selection=null;build();properties();dirty()};box.append(node('h3'),remove);
  }else if(selection?.type==='path'){box.append(node('p','','拖动绿色控制点调整人物走位。每个控制点等分全片时长。'));paths(box,'path',selection.id)}else{const fov=node('input');fov.type='number';fov.min=20;fov.max=90;fov.value=data.camera.fov;fov.setAttribute('aria-label','镜头视角');fov.onchange=()=>{remember();data.camera.fov=Math.max(20,Math.min(90,Number(fov.value)||45));updatePose();dirty()};box.append(node('h3','','垂直视角 FOV（度）'),fov);const type=selection?.type==='target'?'target':'camera';box.append(node('h3','',type==='target'?'镜头注视点路径':'摄像机位置路径'));paths(box,type,null);box.append(node('p','','紫色点是摄像机，金色点是注视目标。拖动两者即可调整镜头朝向。'))}
}
gizmo.addEventListener('dragging-changed',event=>{dragging=event.value;orbit.enabled=!event.value&&!cameraMode;if(event.value){remember();stop()}else{buildPaths();attach();properties();dirty()}});
gizmo.addEventListener('objectChange',()=>{if(!selection||!gizmo.object)return;const obj=selectedActor();if(obj){obj.position=point(gizmo.object.position);obj.size=bounded({x:gizmo.object.scale.x,y:gizmo.object.scale.y,z:gizmo.object.scale.z});obj.yaw=Math.max(-360,Math.min(360,gizmo.object.rotation.y*180/Math.PI))}else{const points=selection.type==='path'?data.objects.find(o=>o.id===selection.id)?.path:sourcePath(selection.type);if(points?.[selection.index])Object.assign(points[selection.index],point(gizmo.object.position))}updatePose()});
let down=null;const ray=new THREE.Raycaster();$('viewport').addEventListener('pointerdown',e=>{down={x:e.clientX,y:e.clientY}});
$('viewport').addEventListener('pointerup',event=>{if(!ready||dragging||!down||Math.hypot(event.clientX-down.x,event.clientY-down.y)>4||gizmo.axis)return;const rect=$('viewport').getBoundingClientRect();ray.setFromCamera(new THREE.Vector2((event.clientX-rect.left)/rect.width*2-1,-(event.clientY-rect.top)/rect.height*2+1),cameraMode?shotCamera:editorCamera);const hits=ray.intersectObjects([...markers,...actorRoot.children],true);if(!hits.length)return;let object=hits[0].object;if(object.userData.marker){select(object.userData.marker);return}while(object&&!object.userData.actorId)object=object.parent;if(object)select({type:'object',id:object.userData.actorId})});
function fields(){for(const key of ['duration','fps','ratio','resolution'])$(key).value=data[key];$('sceneTitle').value=data.title}
for(const key of ['duration','fps','ratio','resolution'])$(key).onchange=()=>{if(!ready)return;remember();data[key]=['duration','fps'].includes(key)?Number($(key).value):$(key).value;data.duration=Math.max(2,Math.min(20,Math.round(data.duration)||5));fields();updatePose();resize();dirty()};
$('sceneTitle').onchange=()=>{remember();data.title=$('sceneTitle').value.trim()||'空间预演';dirty()};$('save').onclick=save;
$('undo').onclick=()=>{if(!undo.length)return;stop();data=undo.pop();selection=null;time=0;fields();build();properties();dirty();$('undo').disabled=!undo.length};
$('exportJson').onclick=()=>{if(!data)return;const url=URL.createObjectURL(new Blob([JSON.stringify({format:'fugue-spatial-v1',scene:data},null,2)],{type:'application/json'})),a=node('a');a.href=url;a.download='赋格空间预演.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)};
// Equal-time keys shared with Blender. Only propose a path for straight walks.
function passDraft(scene,selected){
  const people=scene.objects.filter(o=>o.kind==='person');
  const actor=people.find(o=>o.id===selected)||(people.length===1?people[0]:null);
  if(!actor||actor.path.length<2)throw Error('请选择有行走路径的人物');
  const a=actor.path[0],b=actor.path.at(-1),len=Math.hypot(b.x-a.x,b.z-a.z);
  if(len<1)throw Error('请先设置一段直线走位');
  const dx=(b.x-a.x)/len,dz=(b.z-a.z)/len;
  if(actor.path.some((p,i)=>Math.hypot(p.x-a.x-dx*len*i/(actor.path.length-1),p.z-a.z-dz*len*i/(actor.path.length-1))>.05||Math.abs(p.y-a.y)>.05))
    throw Error('侧绕草案适用于平地、匀速直线走位');
  const scale=Math.max(actor.size.x,actor.size.y,actor.size.z);
  const mix=(u,v,t)=>u+(v-u)*t;
  for(const side of [1,-1]){
    const path=[],targets=[];
    for(let i=0;i<=10;i++){
      const t=i/10,angle=Math.PI*t;
      const along=-scale*(1.25*Math.cos(angle)+2.75*Math.cos(angle)**3);
      const across=side*scale*1.16*Math.sin(angle);
      const x=mix(a.x,b.x,t),z=mix(a.z,b.z,t);
      path.push({x:x+dx*along+dz*across,y:a.y+actor.size.y*(1.55+.7*(1-t)**2),z:z+dz*along-dx*across});
      targets.push({x,y:a.y+1.34*actor.size.y,z});
    }
    const walls=scene.objects.filter(o=>o.kind==='wall'&&!o.path.length);
    let safe=true;
    for(let f=0;f<scene.duration*24;f++){
      const u=f/(scene.duration*24-1)*10,j=Math.min(9,Math.floor(u));
      const [x,y,z]=['x','y','z'].map(k=>mix(path[j][k],path[j+1][k],u-j));
      if(Math.abs(x)>100||Math.abs(z)>100||y>50||targets[j].y>50||walls.some(w=>{
        const r=w.yaw*Math.PI/180,c=Math.cos(r),s=Math.sin(r),X=x-w.position.x,Z=z-w.position.z;
        return Math.abs(X*c-Z*s)<w.size.x/2+.25&&Math.abs(X*s+Z*c)<w.size.z/2+.25;
      })){safe=false;break}
    }
    if(safe)return {...scene,camera:{path,targets,fov:58}};
  }
  throw Error('两侧空间不足，请先检查墙距和走位');
}
$('orbitPass').onclick=()=>{
  if(!ready)return;
  try{
    draft=passDraft(clone(data),selection?.id);draftRevision=revision;
    $('draftSource').textContent='侧绕跟拍 · 只替换相机和注视点，可撤销';
    $('draftContent').textContent='从背后跟拍，经侧面绕到正前方。已检查静态墙体间距，请在应用后播放预演，确认其他物件没有遮挡。视角 58°。';
    $('draft').showModal();
  }catch(e){notice(e.message)}
};
$('selectCamera').onclick=()=>select({type:'camera',index:0});$('selectTarget').onclick=()=>select({type:'target',index:0});
for(const kind of ['translate','rotate','scale'])$(kind).onclick=()=>{if(selection?.type!=='object'&&kind!=='translate'){notice('路径点仅支持移动');return}stop();gizmo.setMode(kind);gizmo.showX=gizmo.showZ=kind!=='rotate'};
$('viewAll').onclick=()=>{cameraMode=false;gizmo.camera=editorCamera;orbit.enabled=true;editorCamera.position.set(12,10,14);orbit.target.set(0,1,0);orbit.update();helper.visible=true};
$('topView').onclick=()=>{cameraMode=false;gizmo.camera=editorCamera;orbit.enabled=true;editorCamera.position.set(.01,24,.01);orbit.target.set(0,0,0);orbit.update();helper.visible=true};
$('cameraView').onclick=()=>{cameraMode=!cameraMode;gizmo.camera=cameraMode?shotCamera:editorCamera;orbit.enabled=!cameraMode;helper.visible=!cameraMode;$('cameraView').classList.toggle('selected',cameraMode)};
document.querySelectorAll('[data-add]').forEach(button=>button.onclick=()=>{if(!ready)return;if(data.objects.length>=32){notice('最多32个物件');return}remember();const kind=button.dataset.add;const obj={id:uid(),kind,name:{person:'人物',box:'方块',wall:'墙体',door:'门洞',tree:'树木',pond:'池塘'}[kind],position:{x:0,y:0,z:0},size:kind==='wall'?{x:4,y:3,z:.2}:kind==='pond'?{x:3,y:.1,z:3}:{x:1,y:1,z:1},yaw:0,action:'stand',path:[]};data.objects.push(obj);selection={type:'object',id:obj.id};stop();time=0;build();properties();dirty()});
$('play').onclick=()=>{if(!ready)return;playing=!playing;if(playing){if(time>=1)time=0;gizmo.detach();$('play').textContent='❚❚ 暂停'}else{stop();attach()}};
$('time').oninput=()=>{stop();time=Number($('time').value);gizmo.detach();updatePose()};
$('plan').onclick=async()=>{if(!ready)return;const prompt=$('prompt').value.trim();if(!prompt){notice('请先输入场景描述');return}$('plan').disabled=true;const original=revision;try{const result=await api(base+'/plan',{method:'POST',body:{prompt,mode:$('planMode').value}});draft=result.scene;draftRevision=original;$('draftSource').textContent=result.source;$('draftContent').textContent=JSON.stringify({title:draft.title,duration:draft.duration,objects:draft.objects,camera:draft.camera},null,2);$('draft').showModal()}catch(e){notice(e.message)}finally{$('plan').disabled=false}};
$('closeDraft').onclick=()=>$('draft').close();$('applyDraft').onclick=()=>{if(!draft)return;if(revision!==draftRevision){notice('生成草案期间场景已修改，请保留当前场景并重新生成草案');return}remember();stop();data=clone(draft);selection=null;time=0;fields();build();properties();dirty();$('draft').close()};
async function media(path,options={}){const response=await fetch('/api/v1/video'+path,{...options,headers:{'X-Music-Client':'web',...options.headers}});const value=await response.json();if(!response.ok)throw Error(typeof value.detail==='string'?value.detail:'任务请求失败');return value}
function showJob(value){job=value;const active=job&&['queued','running'].includes(job.state);$('render').disabled=!!active;$('cancelRender').hidden=!active;$('renderProgress').hidden=!active;if(!job)return;$('renderStatus').textContent=job.error||job.stage;$('renderProgress').value=job.progress||0;if(job.state==='succeeded'){const url='/api/v1/video/jobs/'+job.id+'/output';$('renderVideo').hidden=false;if($('renderVideo').getAttribute('src')!==url)$('renderVideo').src=url;$('downloadVideo').href=url+'?download=true';$('downloadVideo').hidden=false;$('downloadBlend').href='/api/v1/studio'+base+'/project';$('downloadBlend').hidden=false;$('renderStatus').textContent='渲染已完成。结果来自提交时的场景快照；修改后需重新渲染。'}if(active){clearTimeout(pollTimer);pollTimer=setTimeout(poll,1500)}}
async function poll(){if(!job)return;try{showJob(await media('/jobs/'+job.id))}catch(e){$('renderStatus').textContent='状态查询失败，稍后重试';pollTimer=setTimeout(poll,5000)}}
let renderRequest=null;
$('render').onclick=async()=>{if(!ready)return;$('render').disabled=true;try{await save();if(revision!==saved)throw Error('请先保存场景再渲染');if(!renderRequest||renderRequest.version!==version)renderRequest={version,id:uid()+uid().slice(0,8)};const result=await api(base+'/render',{method:'POST',body:{version,request_id:renderRequest.id}});renderRequest=null;showJob({id:result.id,state:'queued',stage:'等待白模渲染',progress:0});poll()}catch(e){notice(e.message);$('render').disabled=false}};
$('cancelRender').onclick=async()=>{try{await media('/jobs/'+job.id+'/cancel',{method:'POST'});$('cancelRender').disabled=true;await poll()}catch(e){notice(e.message)}finally{$('cancelRender').disabled=false}};
window.addEventListener('keydown',event=>{if(event.target.matches('input,textarea,select'))return;if(event.key.toLowerCase()==='w')$('translate').click();if(event.key.toLowerCase()==='e')$('rotate').click();if(event.key.toLowerCase()==='r')$('scale').click();if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='s'){event.preventDefault();save()}});
window.addEventListener('beforeunload',event=>{if(revision!==saved){event.preventDefault();event.returnValue=''}});
function resize(){const rect=$('viewport').parentElement.getBoundingClientRect();renderer.setSize(rect.width,rect.height,false);editorCamera.aspect=rect.width/rect.height;editorCamera.updateProjectionMatrix();const width=$('preview').parentElement.clientWidth;previewRenderer.setSize(width,width/(shotCamera.aspect||16/9),false)}
new ResizeObserver(resize).observe($('viewport').parentElement);
function animate(stamp){requestAnimationFrame(animate);const delta=Math.min(.1,(stamp-last)/1000||0);last=stamp;if(playing&&data){time=Math.min(1,time+delta/data.duration);updatePose();if(time>=1){stop();attach()}}if(!dragging)orbit.update();pathRoot.visible=!playing&&!cameraMode;frustum.visible=!playing&&!cameraMode&&['camera','target'].includes(selection?.type);helper.visible=!!gizmo.object&&!playing&&!cameraMode;grid.visible=!cameraMode;if(cameraMode){const w=$('viewport').clientWidth,h=$('viewport').clientHeight,a=shotCamera.aspect;renderer.setViewport(0,0,w,h);renderer.clear();const sw=Math.min(w,h*a),sh=sw/a;renderer.setViewport((w-sw)/2,(h-sh)/2,sw,sh)}else renderer.setViewport(0,0,$('viewport').clientWidth,$('viewport').clientHeight);renderer.render(world,cameraMode?shotCamera:editorCamera);const visible=[pathRoot.visible,frustum.visible,helper.visible,grid.visible];pathRoot.visible=frustum.visible=helper.visible=grid.visible=false;previewRenderer.render(world,shotCamera);[pathRoot.visible,frustum.visible,helper.visible,grid.visible]=visible}
requestAnimationFrame(animate);
(async()=>{try{if(!cid||!nid)throw Error('请从画境中的空间预演节点进入');const result=await api(base);data=result.scene;geometry=result.geometry;version=result.version;ready=true;$('backCanvas').href='/canvas.html?id='+encodeURIComponent(cid);fields();build();selection={type:'camera',index:0};properties();attach();resize();$('saveState').textContent='已保存到服务器';$('undo').disabled=true;if(!result.render_ready){$('render').disabled=true;$('renderStatus').textContent='服务器未配置Blender，仍可编辑和保存场景'}if(result.ai_ready)$('planMode').value='ai';if(!result.ai_ready){$('planMode').options[1].textContent='AI搭景 · 请先在音乐创作中配置文字模型';$('planMode').options[1].disabled=true}if(result.job)showJob(result.job)}catch(e){notice(e.message);$('saveState').textContent='无法打开';$('render').disabled=true;$('plan').disabled=true}})();
