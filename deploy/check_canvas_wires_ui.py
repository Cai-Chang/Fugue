"""Credential-free browser acceptance for real canvas UI with simulated queue."""
import json,sys,copy,io
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root.parent/'.tools-web-check'))
from playwright.sync_api import sync_playwright
from PIL import Image
out=root/'runtime/canvas-wire-check';out.mkdir(parents=True,exist_ok=True)
state={'id':'fixture','title':'图片工作流验收','version':0,'document':{'nodes':[],'edges':[],'pan_x':0,'pan_y':0,'zoom':1}}
asset={'key':'generated:'+'a'*32,'kind':'image','name':'校园操场日落','url':'/sample.png','poster':'/sample.png','created':1}
runs=[];submissions=[];errors=[]
stub="""document.getElementById('account').textContent='fixture';window.studioSessionReady=Promise.resolve();window.FugueStudio={api:async(p,o={})=>{const r=await fetch('/api/v1/studio'+p,{method:o.method||'GET',headers:{'Content-Type':'application/json'},body:o.body?JSON.stringify(o.body):undefined});const v=await r.json();if(!r.ok)throw Error(v.detail);return v},node:(tag,cls='',text='')=>{const e=document.createElement(tag);e.className=cls;e.textContent=text;return e},notice:t=>{window.lastNotice=t},preview:()=>{},createCanvas:()=>{},recentCanvases:()=>{}};"""
def route(r):
    from urllib.parse import urlsplit
    p=urlsplit(r.request.url).path
    if p=='/api/v1/studio/canvases/fixture':
        if r.request.method=='PUT':
            b=r.request.post_data_json;assert b['version']==state['version'];state.update(title=b['title'],document=b['document'],version=state['version']+1);r.fulfill(json={'version':state['version']});return
        data=copy.deepcopy(state)
        for n in data['document']['nodes']:
            if n.get('resource'):n['asset']=asset
        r.fulfill(json=data);return
    if p=='/api/v1/video/models':r.fulfill(json={'models':[{'id':'qwen-image','kind':'image','name':'Qwen Image','resolutions':['480P','720P','1080P','2K']}]});return
    if p.endswith('/image-runs'):
        if r.request.method=='POST':
            body=r.request.post_data_json;submissions.append(body);assert body['version']==state['version'];run={'id':('b' if len(submissions)==1 else 'c')*32,'job_id':'a'*32,'node_id':body['node_id'],'source_version':body['version'],'state':'queued','stage':'排队中','progress':0,'error':None,'asset':None,'stale':False};runs.append(run);r.fulfill(status=202,json=run);return
        r.fulfill(json={'items':runs});return
    if '/image-runs/' in p:

        if len(submissions)==1:runs[-1].update(state='succeeded',stage='图片生成完成',progress=100,asset=asset)
        else:runs[-1].update(state='failed',stage='生成失败',error='模型服务测试失败')
        r.fulfill(json=runs[-1]);return
    if p=='/api/v1/studio/assets':r.fulfill(json={'items':[asset],'total':1});return
    if p.endswith('creation-hub.js'):r.fulfill(content_type='text/javascript',body=stub);return
    if p.endswith(('sidebar.js','studio-shell.js')):r.fulfill(content_type='text/javascript',body='');return
    if p=='/sample.png':
        b=io.BytesIO();Image.new('RGB',(640,360),'#bfcbd7').save(b,'PNG');r.fulfill(content_type='image/png',body=b.getvalue());return
    f=root/'app/static'/p.lstrip('/');r.fulfill(path=str(f)) if f.is_file() else r.fulfill(status=404,body='')
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',headless=True)
    page=browser.new_page(viewport={'width':1600,'height':1100});page.on('pageerror',lambda e:errors.append(str(e)));page.route('**/*',route)
    page.goto('http://fugue.test/canvas.html?id=fixture');page.wait_for_function("document.querySelector('#canvasSaveStatus').textContent==='已保存到云端'");page.wait_for_timeout(150);page.locator('#addImageWorkflow').click()
    def click_port(port):
        box=port.bounding_box();page.mouse.move(box['x']+box['width']/2,box['y']+box['height']/2);page.wait_for_timeout(180);port.click()
    note=page.locator('[data-kind="note"]');gen=page.locator('[data-kind="image_generator"]');style=page.locator('[data-kind="style"]');assert style.locator('.workflow-palette-icon svg').count()==1 and style.locator('.workflow-style-picker img').count()==0
    page.mouse.move(1400,90);page.wait_for_timeout(200)
    assert note.locator('.workflow-port.output').evaluate('(e)=>getComputedStyle(e).opacity')=='0'
    r=note.bounding_box();page.mouse.move(r['x']+r['width']-1,r['y']+r['height']/2);page.wait_for_timeout(200)
    assert note.locator('.workflow-port.output').evaluate('(e)=>getComputedStyle(e).opacity')=='1'
    assert note.locator('.workflow-port.input').evaluate('(e)=>getComputedStyle(e).opacity')=='0'
    page.mouse.move(r['x']+r['width']/2,r['y']+r['height']/2);page.wait_for_timeout(200);assert note.locator('.workflow-port.output').evaluate('(e)=>getComputedStyle(e).opacity')=='0'
    def point(path):return path.evaluate('(p)=>{const s=p.getPointAtLength(p.getTotalLength()*.5),m=p.getScreenCTM();return {x:s.x*m.a+s.y*m.c+m.e,y:s.x*m.b+s.y*m.d+m.f}}')
    def edge_menu(path):
        pos=point(path);page.mouse.click(pos['x'],pos['y'],button='right');page.locator('.workflow-wire-menu').wait_for()
    path=page.locator('.workflow-edge').first;pos=point(path);page.mouse.move(pos['x'],pos['y']);page.wait_for_timeout(250)
    flow=path.locator('..').locator('.workflow-edge-stream-piece').first;assert flow.evaluate('(e)=>getComputedStyle(e).animationPlayState')=='running';assert path.locator('..').locator('.workflow-edge-flow').evaluate('(e)=>getComputedStyle(e).opacity')=='1';assert flow.evaluate('(e)=>getComputedStyle(e).strokeLinecap')=='butt';assert flow.evaluate('(e)=>getComputedStyle(e).filter')=='none'
    assert float(flow.evaluate('(e)=>getComputedStyle(e).animationDuration').removesuffix('s'))<1
    assert len(flow.evaluate('(e)=>getComputedStyle(e).strokeDasharray').split(','))==2
    before=flow.evaluate('(e)=>getComputedStyle(e).strokeDashoffset');page.wait_for_timeout(140);assert flow.evaluate('(e)=>getComputedStyle(e).strokeDashoffset')!=before
    assert path.evaluate('(e)=>getComputedStyle(e).strokeDasharray')=='none'
    assert path.locator('..').locator('.workflow-edge-stream-piece').count()==16;assert page.locator('.workflow-edge-aura').count()==0
    page.screenshot(path=str(out/'stream-hover.png'))
    edge_menu(path);assert page.locator('.workflow-wire-menu').get_by_role('menuitem').count()==5
    page.screenshot(path=str(out/'wire-menu.png'))
    page.locator('.workflow-wire-menu').get_by_role('menuitem',name='◉ 画风节点',exact=True).click();assert page.locator('.canvas-node').count()==4 and page.locator('.workflow-edge').count()==3
    page.locator('#saveCanvas').click();page.wait_for_function("document.querySelector('#canvasSaveStatus').textContent==='已保存到云端'")
    new_id=next(n['id'] for n in state['document']['nodes'] if n['kind']=='style' and not n['text']);assert sum(e['target']==new_id for e in state['document']['edges'])==1 and sum(e['source']==new_id for e in state['document']['edges'])==1
    page.reload();page.wait_for_timeout(200);page.locator('[data-node-id="'+new_id+'"]').wait_for();assert page.locator('.workflow-edge').count()==3
    page.locator('#closeWorkflowPanel').click();page.locator('[data-node-id="'+new_id+'"] .canvas-node-remove').click();page.locator('#undoCanvas').evaluate('(button)=>button.click()');assert page.locator('.workflow-edge').count()==3
    page.locator('[data-node-id="'+new_id+'"] .canvas-node-remove').click();assert page.locator('.workflow-edge').count()==1
    # Reconnect a source and target by clicking pluses in reverse order.
    click_port(gen.locator('[data-input-node]'));click_port(note.locator('[data-output-node]'));assert page.locator('.workflow-edge').count()==2
    path=page.locator('.workflow-edge').last;pos=point(path);page.mouse.dblclick(pos['x'],pos['y']);assert page.locator('.workflow-edge').count()==1
    page.locator('#undoCanvas').evaluate('(button)=>button.click()');assert page.locator('.workflow-edge').count()==2
    path=page.locator('.workflow-edge').last;edge_menu(path);page.locator('.workflow-wire-menu').get_by_role('menuitem',name='删除连接线',exact=True).click();assert page.locator('.workflow-edge').count()==1
    # Drag from the output to the hidden input; the edge zone reveals the plus.
    a=note.locator('[data-output-node]').bounding_box();b=gen.locator('[data-input-node]').bounding_box();page.mouse.move(a['x']+a['width']/2,a['y']+a['height']/2);page.wait_for_timeout(180);page.mouse.down();page.mouse.move(b['x']+b['width']/2,b['y']+b['height']/2,steps=10);assert page.locator('.workflow-wire-preview').count()==1;preview=page.locator('.workflow-wire-preview');assert preview.get_attribute('fill')=='none' and preview.evaluate('(e)=>getComputedStyle(e).fill')=='none';assert preview.evaluate('(e)=>getComputedStyle(e).strokeDasharray')!='none';page.screenshot(path=str(out/'drag-dashed-preview.png'));page.mouse.up();assert page.locator('.workflow-edge').count()==2 and page.locator('.workflow-wire-preview').count()==0
    # Insert an image generator, undo the whole insertion in one step.
    path=page.locator('.workflow-edge').last;edge_menu(path);page.locator('.workflow-wire-menu').get_by_role('menuitem',name='✧ 图片生成节点',exact=True).click();assert page.locator('[data-kind="image_generator"]').count()==2
    page.locator('#undoCanvas').evaluate('(button)=>button.click()');assert page.locator('[data-kind="image_generator"]').count()==1 and page.locator('.workflow-edge').count()==2
    page.locator('#zoomCanvasOut').click();path=page.locator('.workflow-edge').last;edge_menu(path);page.locator('.workflow-wire-menu').get_by_role('menuitem',name='Ｔ 文字节点',exact=True).click();assert page.locator('[data-kind="note"]').count()==2
    page.locator('#undoCanvas').evaluate('(button)=>button.click()');assert page.locator('.workflow-edge').count()==2
    edge_menu(page.locator('.workflow-edge').last);page.keyboard.press('Escape');assert page.locator('.workflow-wire-menu').count()==0
    page.screenshot(path=str(out/'canvas-connections.png'))
    assert not errors and not submissions,(errors,submissions)
    (out/'result.json').write_text(json.dumps({'passed':True,'checks':['palette icon','hidden ports','edge hover only','tapered monochrome fine-line stream with moving dash offset','unfilled dashed drag preview','solid connected line','right click menu','insert style and persist','delete and undo','reverse click connect','double click delete retained','context delete','drag preview and connect','insert generator undo','insert text at zoom','Escape dismissal'],'errors':errors},ensure_ascii=False,indent=2),encoding='utf-8');browser.close()
print('CANVAS_WIRES_UI_PASS')
