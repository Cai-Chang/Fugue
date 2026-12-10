"""Credential-free browser acceptance for real canvas UI with simulated queue."""
import json,sys,copy,io
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root.parent/'.tools-web-check'))
from playwright.sync_api import sync_playwright
from PIL import Image
out=root/'runtime/canvas-editor-check';out.mkdir(parents=True,exist_ok=True)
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
    page.goto('http://fugue.test/canvas.html?id=fixture');page.wait_for_function("document.querySelector('#canvasSaveStatus').textContent==='已保存到云端'");page.wait_for_timeout(150)
    assert page.locator('.canvas-toolbar').count()==0
    assert page.locator('#workflow-nodes #addImageWorkflow').count()==1 and page.locator('#workflow-nodes #addCanvasNote').count()==1 and page.locator('#workflow-nodes #uploadCanvasImage').count()==1 and page.locator('#workflow-nodes #undoCanvas').count()==1
    assert page.locator('.canvas-bottom-tools button').count()==7
    assert page.locator('.canvas-bottom-tools button[aria-disabled="true"]').count()==7
    page.locator('#addImageWorkflow').click();note=page.locator('[data-kind="note"]');style=page.locator('[data-kind="style"]');gen=page.locator('[data-kind="image_generator"]')
    note.locator('textarea').fill('字体放大仍要清晰，节点名称稍加粗，正文保持正常。')
    style.locator('textarea').fill('自然人像摄影风格，柔和窗光，真实皮肤纹理和衣料质感。')
    assert int(note.locator('.canvas-node-header>span').evaluate('(e)=>getComputedStyle(e).fontWeight'))>=600
    assert note.locator('textarea').evaluate('(e)=>getComputedStyle(e).fontWeight')=='400'
    for selector in ['#canvasTitle','#canvasSaveStatus','.canvas-node-header>span','.canvas-note-text','.workflow-field','.workflow-status','#canvasZoom','.canvas-stage-tools button']:
        assert page.locator(selector).first.evaluate('(e)=>getComputedStyle(e).color')=='rgb(0, 0, 0)',selector
    assert gen.locator('textarea').evaluate('(e)=>getComputedStyle(e,"::placeholder").color')=='rgb(0, 0, 0)'
    page.locator('#saveCanvas').click();page.wait_for_function("document.querySelector('#canvasSaveStatus').textContent==='已保存到云端'");snapshot=json.dumps(state['document'],sort_keys=True)
    selected=page.locator('.canvas-node.selected').get_attribute('data-node-id');dock=page.locator('.canvas-bottom-tools').bounding_box()
    for button in page.locator('.canvas-bottom-tools button').all():
        assert '待接入' in button.get_attribute('title');r=button.bounding_box();page.mouse.click(r['x']+r['width']/2,r['y']+r['height']/2)
    page.wait_for_timeout(150);assert json.dumps(state['document'],sort_keys=True)==snapshot and page.locator('.canvas-node.selected').get_attribute('data-node-id')==selected
    font=note.locator('textarea').evaluate('(e)=>getComputedStyle(e).fontSize')
    for _ in range(7):page.locator('#zoomCanvasIn').click()
    assert page.locator('#canvasZoom').inner_text()=='300%'
    plane=page.locator('#canvasPlane');assert plane.evaluate('(e)=>getComputedStyle(e).transform')=='none' and plane.evaluate('(e)=>getComputedStyle(e).willChange')=='auto' and abs(float(plane.evaluate('(e)=>getComputedStyle(e).zoom'))-3)<.01
    assert note.locator('textarea').evaluate('(e)=>getComputedStyle(e).fontSize')==font
    assert abs(note.bounding_box()['width']-note.evaluate('(e)=>e.offsetWidth')*3)<3
    after=page.locator('.canvas-bottom-tools').bounding_box();assert abs(after['width']-dock['width'])<1 and abs(after['height']-dock['height'])<1
    page.locator('#toggleDramaGuide').click();page.get_by_role('button',name='第2步：输入故事',exact=True).click();page.locator('#dramaStepAction').click();page.locator('#hideDramaGuide').click();page.screenshot(path=str(out/'text-at-300-percent.png'))
    page.locator('#fitCanvas').click();page.screenshot(path=str(out/'editor-desktop.png'))
    page.locator('[data-workflow-tab="nodes"]').click();page.locator('#addCanvasNote').click();assert page.locator('[data-kind="note"]').count()==2
    page.locator('#closeWorkflowPanel').click();page.locator('[data-kind="note"]').last.locator('.canvas-node-remove').click();assert page.locator('[data-kind="note"]').count()==1;page.keyboard.press('Control+z');assert page.locator('[data-kind="note"]').count()==2
    page.locator('[data-workflow-tab="nodes"]').click();assert page.locator('#undoCanvas').is_visible()
    page.locator('#closeWorkflowPanel').click();page.set_viewport_size({'width':390,'height':844});page.locator('#fitCanvas').click();page.screenshot(path=str(out/'editor-mobile.png'))
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    a=page.locator('.canvas-bottom-tools').bounding_box();b=page.locator('.canvas-bottom-navigation').bounding_box();assert b['y']+b['height']<=a['y']
    assert not errors and not submissions,(errors,submissions)
    (out/'result.json').write_text(json.dumps({'passed':True,'checks':['no duplicate top toolbar','left node entries and undo','all black text','semi-bold titles normal body','native layout zoom at 300%','unscaled fixed tool docks','seven visual-only bottom tools','keyboard undo','mobile layout without overlap'],'errors':errors},ensure_ascii=False,indent=2),encoding='utf-8');browser.close()
print('CANVAS_EDITOR_UI_PASS')
