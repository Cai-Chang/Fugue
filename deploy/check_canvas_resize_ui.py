"""Fixture-only UI acceptance: resize, save/reopen, undo and zoom coordinates."""
import json,sys,copy,base64
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root.parent/'.tools-web-check'))
from playwright.sync_api import sync_playwright
out=root/'runtime/canvas-resize-check';out.mkdir(parents=True,exist_ok=True)
state={'id':'fixture','title':'卡片尺寸验收','version':0,'document':{'nodes':[{'id':'note1','kind':'note','x':40,'y':35,'width':300,'text':'校园重逢的故事，保留原字号。'}, {'id':'image1','kind':'image','x':550,'y':35,'width':300,'resource':'upload:abc','asset':{'name':'参考图','url':'/sample.png'}}],'pan_x':0,'pan_y':0,'zoom':1}}
state['document']['nodes'].append({'id':'video1','kind':'video','x':550,'y':440,'width':300,'resource':'generated:abc','asset':{'name':'视频','url':'/sample.mp4'}})
stub="""document.getElementById('account').textContent='fixture';window.studioSessionReady=Promise.resolve();window.FugueStudio={api:async(p,o={})=>{const r=await fetch('/api/v1/studio'+p,{method:o.method||'GET',headers:{'Content-Type':'application/json'},body:o.body?JSON.stringify(o.body):undefined});if(!r.ok)throw Error('保存失败');return r.json()},node:(tag,cls='',text='')=>{const e=document.createElement(tag);e.className=cls;e.textContent=text;return e},notice:()=>{},assetLibrary:()=>{},preview:()=>{},createCanvas:()=>{},recentCanvases:()=>{}};"""
def route(r):
    from urllib.parse import urlsplit
    p=urlsplit(r.request.url).path
    if p=='/api/v1/studio/canvases/fixture':
        if r.request.method=='PUT':
            b=r.request.post_data_json;assert b['version']==state['version'];state.update(title=b['title'],document=b['document'],version=state['version']+1);r.fulfill(json={'version':state['version']});return
        data=copy.deepcopy(state)
        for n in data['document']['nodes']:
            if n['kind']=='image':n['asset']={'name':'参考图','url':'/sample.png'}
            if n['kind']=='video':n['asset']={'name':'视频','url':'/sample.mp4'}
        r.fulfill(json=data);return
    if p=='/api/v1/video/models':r.fulfill(json={'models':[]});return
    if p.endswith('/image-runs'):r.fulfill(json={'items':[]});return
    if p.endswith('creation-hub.js'):r.fulfill(content_type='text/javascript',body=stub);return
    if p.endswith(('sidebar.js','studio-shell.js')):r.fulfill(content_type='text/javascript',body='');return
    if p=='/sample.png':
        import io
        from PIL import Image
        b=io.BytesIO();Image.new('RGB',(320,180),'#a4bdd0').save(b,'PNG');r.fulfill(content_type='image/png',body=b.getvalue());return
    f=root/'app/static'/p.lstrip('/');r.fulfill(path=str(f)) if f.is_file() else r.fulfill(status=404,body='')
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',headless=True)
    page=browser.new_page(viewport={'width':1440,'height':1000});errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.route('**/*',route)
    page.goto('http://fugue.test/canvas.html?id=fixture');note=page.locator('[data-node-id="note1"]');note.wait_for();page.locator('#closeWorkflowPanel').click()
    def drag(card,direction,dx,dy):
        card.locator('.canvas-node-header').click();h=card.locator('[data-resize="'+direction+'"]');b=h.bounding_box();x=b['x']+b['width']/2;y=b['y']+b['height']/2
        page.mouse.move(x,y);page.mouse.down();page.mouse.move(x+dx,y+dy,steps=8);page.mouse.up()
    old=note.bounding_box();font=note.locator('textarea').evaluate('(e)=>getComputedStyle(e).fontSize')
    drag(note,'se',100,70);new=note.bounding_box();assert abs(new['width']-old['width']-100)<2 and abs(new['height']-old['height']-70)<2
    assert note.locator('textarea').evaluate('(e)=>getComputedStyle(e).fontSize')==font
    page.locator('#saveCanvas').click();page.wait_for_function("document.querySelector('#canvasSaveStatus').textContent==='已保存到云端'")
    page.reload();note.wait_for();page.locator('#closeWorkflowPanel').click();restored=note.bounding_box();assert abs(restored['height']-new['height'])<2
    drag(note,'e',60,40);assert abs(note.bounding_box()['height']-restored['height'])<2
    page.locator('#undoCanvas').evaluate('(button)=>button.click()');assert abs(note.bounding_box()['width']-restored['width'])<2
    page.locator('#zoomCanvasOut').click();zoom=float(page.locator('#canvasZoom').inner_text().strip('%'))/100
    before=note.bounding_box();drag(note,'se',60,40);after=note.bounding_box();assert abs(after['width']-before['width']-60)<2
    page.locator('#undoCanvas').evaluate('(button)=>button.click()');image=page.locator('[data-node-id="image1"]');before=image.bounding_box();drag(image,'se',60,30);after=image.bounding_box();assert abs(before['width']/before['height']-after['width']/after['height'])<.015
    assert image.locator('img').evaluate('(e)=>getComputedStyle(e).objectFit')=='contain'
    video=page.locator('[data-node-id="video1"]');before=video.bounding_box();drag(video,'se',45,20);after=video.bounding_box()
    assert abs(before['width']/before['height']-after['width']/after['height'])<.015
    assert video.locator('video').evaluate('(e)=>getComputedStyle(e).objectFit')=='contain'
    page.locator('#saveCanvas').click();page.wait_for_function("document.querySelector('#canvasSaveStatus').textContent==='已保存到云端'")
    page.screenshot(path=str(out/'resized-canvas.png'));assert not errors,errors
    (out/'result.json').write_text(json.dumps({'passed':True,'fixture_only':True,'checks':['legacy node opens','independent width height','font unchanged','save and reload','edge resizing','undo geometry','zoom coordinate mapping','media ratio retained'],'errors':errors},ensure_ascii=False,indent=2),encoding='utf-8');browser.close()
print('CANVAS_RESIZE_UI_PASS')
