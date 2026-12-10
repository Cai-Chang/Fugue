"""Credential-free browser acceptance for real canvas UI with simulated queue."""
import json,sys,copy,io
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root.parent/'.tools-web-check'))
from playwright.sync_api import sync_playwright
from PIL import Image
out=root/'runtime/canvas-workflow-check';out.mkdir(parents=True,exist_ok=True)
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
    page.goto('http://fugue.test/canvas.html?id=fixture');page.wait_for_function("document.querySelector('#canvasSaveStatus').textContent==='已保存到云端'");page.wait_for_timeout(100)
    page.locator('#addImageWorkflow').click();assert page.locator('.canvas-node').count()==3 and page.locator('.workflow-edge').count()==2
    page.locator('[data-kind="note"] textarea').fill('大学校园，纸飞机飞过操场，远处是图书馆。')
    page.locator('[data-kind="style"] textarea').fill('日系动画，金色日落，柔和光线。')
    page.locator('[aria-label="图片清晰度"]').select_option('480P');page.locator('.workflow-run').click()
    page.locator('.workflow-output img').wait_for();assert len(submissions)==1
    page.locator('#saveCanvas').click();page.wait_for_function("document.querySelector('#canvasSaveStatus').textContent==='已保存到云端'")
    assert state['document']['nodes'][2]['resource']==asset['key']
    page.reload();page.locator('.workflow-output img').wait_for();assert page.locator('.workflow-edge').count()==2
    page.locator('#openCanvasAssets').click();page.locator('.workflow-library-card').wait_for();page.locator('.workflow-library-card').click();assert page.locator('[data-kind="image"]').count()==1
    page.locator('#closeWorkflowPanel').click();page.locator('#fitCanvas').click()
    def click_port(port):
        box=port.bounding_box();page.mouse.move(box['x']+box['width']/2,box['y']+box['height']/2);page.wait_for_timeout(180);port.click()
    source=page.locator('[data-kind="image"] [data-output-node]');target=page.locator('[data-kind="image_generator"] [data-input-node]');click_port(source);click_port(target);assert page.locator('.workflow-edge').count()==3
    page.locator('[data-kind="image"] .canvas-node-remove').click();assert page.locator('.workflow-edge').count()==2
    page.locator('#undoCanvas').evaluate('(button)=>button.click()');assert page.locator('.workflow-edge').count()==3
    path=page.locator('.workflow-edge').last;path.focus();path.press('Delete');assert page.locator('.workflow-edge').count()==2
    page.locator('#undoCanvas').evaluate('(button)=>button.click()');assert page.locator('.workflow-edge').count()==3
    page.locator('.workflow-edge').last.focus();page.locator('.workflow-edge').last.press('Delete');assert page.locator('.workflow-edge').count()==2
    a=source.bounding_box();b=target.bounding_box();page.mouse.move(a['x']+a['width']/2,a['y']+a['height']/2);page.mouse.down();page.mouse.move(b['x']+b['width']/2,b['y']+b['height']/2,steps=8);page.mouse.up();assert page.locator('.workflow-edge').count()==3
    page.locator('.workflow-run').click();page.wait_for_function("document.querySelector('.workflow-status').textContent.includes('模型服务测试失败')");assert page.locator('.workflow-output img').count()==1 and not page.locator('.workflow-run').is_disabled()
    page.locator('#fitCanvas').click();page.screenshot(path=str(out/'workflow-desktop.png'))
    page.set_viewport_size({'width':390,'height':844});page.locator('#openCanvasAssets').click();page.locator('.workflow-library-card').wait_for();page.screenshot(path=str(out/'workflow-mobile.png'))
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    assert not errors,errors
    (out/'result.json').write_text(json.dumps({'passed':True,'fixture_only':True,'submissions':submissions,'checks':['template','prompt settings','queue and output','save reload','asset library','connect','delete prune','undo graph','keyboard remove edge','drag connection','failed retry preserves previous output','mobile width'],'errors':errors},ensure_ascii=False,indent=2),encoding='utf-8');browser.close()
print('CANVAS_WORKFLOW_UI_PASS')
