"""Credential-free browser acceptance for real canvas UI with simulated queue."""
import json,sys,copy,io
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root.parent/'.tools-web-check'))
from playwright.sync_api import sync_playwright
from PIL import Image
out=root/'runtime/canvas-cloud-check';out.mkdir(parents=True,exist_ok=True)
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
original_route=route
fail_next=False

def route(r):
    global fail_next
    if r.request.method=='PUT' and '/canvases/fixture' in r.request.url and fail_next:
        fail_next=False;r.fulfill(status=503,json={'detail':'保存服务暂不可用'});return
    original_route(r)

with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',headless=True)
    page=browser.new_page(viewport={'width':1500,'height':950});page.on('pageerror',lambda e:errors.append(str(e)));page.route('**/*',route)
    page.goto('http://fugue.test/canvas.html?id=fixture');cloud=page.locator('#canvasSaveStatus');page.wait_for_function("document.querySelector('#canvasSaveStatus').dataset.saved==='true'")
    page.wait_for_timeout(200);assert cloud.locator('svg').evaluate('(e)=>getComputedStyle(e).stroke')=='rgb(25, 166, 91)'
    title=page.locator('#canvasTitle');title.fill('风');page.wait_for_timeout(200);assert cloud.get_attribute('data-saved')=='false';assert cloud.locator('svg').evaluate('(e)=>getComputedStyle(e).stroke')=='rgb(150, 155, 154)'
    short=cloud.bounding_box();box=title.bounding_box();assert abs(short['x']-box['x']-box['width']-5)<2
    cloud.hover();assert cloud.evaluate('(e)=>getComputedStyle(e,"::after").content')=='"未保存到云端"';assert cloud.evaluate('(e)=>getComputedStyle(e,"::after").visibility')=='visible'
    title.fill('风吹过我们的盛夏与约好的天涯');long=cloud.bounding_box();assert long['x']>short['x']+150
    box=title.bounding_box();assert abs(long['x']-box['x']-box['width']-5)<2
    page.locator('#saveCanvas').click();page.wait_for_function("document.querySelector('#canvasSaveStatus').dataset.saved==='true'");cloud.hover();assert cloud.get_attribute('title')=='已保存到云端';assert cloud.evaluate('(e)=>getComputedStyle(e,"::after").content')=='"已保存到云端"';page.screenshot(path=str(out/'saved-long-title.png'))
    title.fill('未保存测试');fail_next=True;page.locator('#saveCanvas').click();page.wait_for_function("document.querySelector('#canvasSaveStatus').dataset.message.includes('保存失败')");assert cloud.get_attribute('data-saved')=='false' and cloud.get_attribute('title')=='未保存到云端';cloud.hover();page.screenshot(path=str(out/'unsaved-title.png'))
    page.locator('#saveCanvas').click();page.wait_for_function("document.querySelector('#canvasSaveStatus').dataset.saved==='true'");page.reload();page.wait_for_function("document.querySelector('#canvasSaveStatus').dataset.saved==='true'");assert title.input_value()=='未保存测试'
    title.fill('风');page.locator('#saveCanvas').click();page.wait_for_function("document.querySelector('#canvasSaveStatus').dataset.saved==='true'");cloud.hover();page.screenshot(path=str(out/'saved-short-title.png'))
    page.set_viewport_size({'width':390,'height':844});title.fill('这是一个很长很长的画境名称用于验证手机端布局不会溢出'*3);page.screenshot(path=str(out/'mobile-long-title.png'))
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    b=cloud.bounding_box();assert b['x']+b['width']<390 and b['x']>=0
    assert not errors,errors
    (out/'result.json').write_text(json.dumps({'passed':True,'checks':['green saved cloud','gray unsaved cloud','hover status text','width follows short and long names','failed save stays gray','retry and reload','mobile long title bounds'],'errors':errors},ensure_ascii=False,indent=2),encoding='utf-8');browser.close()
print('CANVAS_CLOUD_UI_PASS')
