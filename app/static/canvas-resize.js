/* World-coordinate resizing; media cards keep their box ratio, fonts stay fixed. */
(function(root){
  function geometry(start,direction,dx,dy,locked=false){
    const west=direction.includes('w'),east=direction.includes('e'),north=direction.includes('n'),south=direction.includes('s');
    let width=start.width+(east?dx:west?-dx:0),height=start.height+(south?dy:north?-dy:0);
    if(locked){
      const sx=width/start.width,sy=height/start.height;
      let scale=(east||west)&&(north||south)?(Math.abs(sx-1)>=Math.abs(sy-1)?sx:sy):(east||west?sx:sy);
      scale=Math.max(Math.max(180/start.width,120/start.height),Math.min(Math.min(1600/start.width,1600/start.height),scale));
      width=start.width*scale;height=start.height*scale;
    }else{width=Math.max(180,Math.min(1600,width));height=Math.max(120,Math.min(1600,height))}
    width=Math.round(width);height=Math.round(height);
    const x=start.x+(west?start.width-width:locked&&!east?(start.width-width)/2:0);
    const y=start.y+(north?start.height-height:locked&&!south?(start.height-height)/2:0);
    return {x:Math.max(-1000000,Math.min(1000000,x)),y:Math.max(-1000000,Math.min(1000000,y)),width,height};
  }
  function install(card,item,options){
    const paint=()=>{card.classList.add('sized');card.style.left=item.x+'px';card.style.top=item.y+'px';card.style.width=item.width+'px';card.style.height=item.height+'px';card.dispatchEvent(new Event('canvas:geometry',{bubbles:true}))};
    if(Number.isFinite(item.height))paint();
    const labels={n:'上边',s:'下边',e:'右边',w:'左边',nw:'左上角',ne:'右上角',sw:'左下角',se:'右下角'};
    for(const direction of Object.keys(labels)){
      const handle=document.createElement('button');handle.type='button';handle.className='canvas-resize-handle handle-'+direction;handle.dataset.resize=direction;
      handle.setAttribute('aria-label','调整卡片尺寸：'+labels[direction]);handle.title=labels[direction]+'缩放（方向键微调，Shift加速）';card.append(handle);
      const startBox=()=>({x:item.x,y:item.y,width:card.offsetWidth,height:card.offsetHeight});
      let drag=null;
      handle.onpointerdown=event=>{
        if(event.button!==0)return;event.preventDefault();event.stopPropagation();options.select();
        drag={...startBox(),clientX:event.clientX,clientY:event.clientY,zoom:options.zoom(),changed:false};
        options.start();card.classList.add('resizing');handle.setPointerCapture(event.pointerId);
      };
      handle.onpointermove=event=>{
        if(!drag||!handle.hasPointerCapture(event.pointerId))return;
        const next=geometry(drag,direction,(event.clientX-drag.clientX)/drag.zoom,(event.clientY-drag.clientY)/drag.zoom,['image','video'].includes(item.kind));
        if(!drag.changed&&next.width===drag.width&&next.height===drag.height)return;
        if(!drag.changed){options.remember();drag.changed=true}
        Object.assign(item,next);paint();
      };
      const finish=event=>{if(!drag)return;const changed=drag.changed;drag=null;if(handle.hasPointerCapture(event.pointerId))handle.releasePointerCapture(event.pointerId);card.classList.remove('resizing');options.end(changed)};
      handle.onpointerup=finish;handle.onpointercancel=finish;handle.onlostpointercapture=finish;
      handle.onkeydown=event=>{
        const delta={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[event.key];if(!delta)return;
        event.preventDefault();event.stopPropagation();options.remember();Object.assign(item,geometry(startBox(),direction,delta[0]*(event.shiftKey?10:1),delta[1]*(event.shiftKey?10:1),['image','video'].includes(item.kind)));paint();options.end(true);
      };
    }
  }
  if(typeof module!=='undefined'&&module.exports)module.exports={geometry};else root.CanvasResize={geometry,install};
})(globalThis);
