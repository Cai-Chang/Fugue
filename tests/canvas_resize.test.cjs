const test=require('node:test'),assert=require('node:assert/strict'),{geometry}=require('../app/static/canvas-resize.js');
test('notes resize freely, preserving opposite edge and original input',()=>{
 const s={x:20,y:30,width:300,height:260};assert.deepEqual(geometry(s,'se',100,80),{x:20,y:30,width:400,height:340});
 const n=geometry(s,'nw',-40,-60);assert.equal(n.x+n.width,320);assert.equal(n.y+n.height,290);assert.equal(s.width,300);
});
test('single edges change only their axis on notes and enforce limits',()=>{
 const s={x:0,y:0,width:300,height:260};assert.equal(geometry(s,'e',60,90).height,260);assert.equal(geometry(s,'s',60,90).width,300);
 assert.equal(geometry(s,'se',-999,-999).width,180);assert.equal(geometry(s,'se',9999,9999).height,1600);
});
test('media corners and edges preserve box ratio and opposite anchors',()=>{
 const s={x:20,y:30,width:400,height:300};for(const d of ['se','sw','ne','nw','n','s','e','w']){const n=geometry(s,d,80,60,true);assert.ok(Math.abs(n.width/n.height-4/3)<.01)}
 const n=geometry(s,'nw',-80,-60,true);assert.equal(n.x+n.width,420);assert.equal(n.y+n.height,330);
});
