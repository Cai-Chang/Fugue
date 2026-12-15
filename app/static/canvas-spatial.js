window.CanvasSpatial={render(card,item,options){
  const {node,api,notice}=FugueStudio;card.querySelector('.canvas-node-header span').textContent='空间预演';
  const body=node('div','workflow-generator'),title=node('strong','','先搭空间，再确定镜头。'),hint=node('p','','白模场景 · 人物走位 · 镜头轨迹'),open=node('button','studio-primary','进入三维工作室 ↗');
  open.type='button';open.onclick=async()=>{open.disabled=true;try{await options.save();if(!options.isSaved())throw Error('请先保存画布');location.assign('/spatial.html?canvas='+encodeURIComponent(options.cid())+'&node='+encodeURIComponent(item.id))}catch(e){notice(e.message);open.disabled=false}};
  body.append(title,hint,open);card.append(body);
  if(!options.cid())return;
  api('/canvases/'+options.cid()+'/spatial/'+item.id).then(data=>{if(!card.isConnected)return;hint.textContent=data.scene.objects.length+'个物件 · '+data.scene.duration+'秒 · '+data.scene.resolution;
    if(data.job){const status=node('p','',data.job.error||data.job.stage);body.append(status);if(data.job.state==='succeeded'){const video=node('video');video.src='/api/v1/video/jobs/'+data.job.id+'/output';video.controls=true;video.preload='metadata';video.style.width='100%';const link=node('a','studio-secondary','下载白模视频');link.href=video.src+'?download=true';body.append(video,link)}}
  }).catch(()=>{hint.textContent='保存画布后进入三维工作室，创建白模场景。'});
}};
