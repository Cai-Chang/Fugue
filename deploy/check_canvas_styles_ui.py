"""Credential-free browser acceptance for real canvas UI with simulated queue."""
import json,sys,copy,io
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root.parent/'.tools-web-check'))
from playwright.sync_api import sync_playwright
from PIL import Image
out=root/'runtime/canvas-style-check';out.mkdir(parents=True,exist_ok=True)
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
    page=browser.new_page(viewport={'width':1500,'height':1040});page.on('pageerror',lambda e:errors.append(str(e)));page.route('**/*',route)
    page.goto('http://fugue.test/canvas.html?id=fixture');page.wait_for_function("document.querySelector('#canvasSaveStatus').textContent==='已保存到云端'");page.wait_for_timeout(150)
    page.locator('#addImageWorkflow').click();style=page.locator('[data-kind="style"]');original=style.locator('textarea').input_value();style.locator('[aria-label="选择画风"]').click()
    dialog=page.locator('.style-atlas');assert dialog.get_attribute('open') is not None;assert dialog.locator('.style-atlas-card').count()==18
    page.wait_for_function("Array.from(document.querySelectorAll('.style-atlas-card img')).slice(0,6).every(i=>i.complete&&i.naturalWidth>0)")
    page.screenshot(path=str(out/'pearl-style-gallery.png'))
    dialog.get_by_role('button',name='东方美学',exact=True).click();assert dialog.locator('.style-atlas-card').count()==3
    search=dialog.locator('input[type="search"]');search.fill('水墨');assert dialog.locator('.style-atlas-card').count()==1
    search.fill('不存在的画风');assert dialog.locator('.style-atlas-empty').count()==1;dialog.get_by_role('button',name='清空筛选').click();assert dialog.locator('.style-atlas-card').count()==18
    dialog.locator('[data-style-id="ink"] .style-card-view').click();assert dialog.locator('.style-detail-info h3').inner_text()=='水墨留山';prompt=dialog.locator('[aria-label="风格提示词"]');preset=prompt.input_value();assert '水墨' in preset
    page.screenshot(path=str(out/'pearl-style-detail.png'))
    prompt.fill('自定义风格');dialog.get_by_role('button',name='恢复预设',exact=True).click();assert prompt.input_value()==preset
    dialog.get_by_role('button',name='应用到画风节点 ↗',exact=True).click();page.locator('.style-atlas').wait_for(state='detached');assert page.locator('.style-atlas').count()==0 and style.locator('textarea').input_value()==preset
    assert style.locator('.workflow-style-picker').inner_text().startswith('水墨留山')
    page.locator('#saveCanvas').click();page.wait_for_function("document.querySelector('#canvasSaveStatus').textContent==='已保存到云端'");page.reload();style.wait_for();assert style.locator('textarea').input_value()==preset
    page.locator('#closeWorkflowPanel').click();page.locator('#fitCanvas').click();style.locator('[aria-label="选择画风"]').click();dialog=page.locator('.style-atlas');assert dialog.locator('.style-atlas-card.selected').count()==1
    dialog.locator('[aria-label="关闭画风图鉴"]').click();assert style.locator('textarea').input_value()==preset
    style.locator('[aria-label="选择画风"]').click();dialog.locator('[data-style-id="anime"] .style-card-apply').click();assert '日系' in style.locator('textarea').input_value()
    page.locator('#undoCanvas').evaluate('(button)=>button.click()');assert style.locator('textarea').input_value()==preset
    style.locator('[aria-label="选择画风"]').click();dialog.locator('[data-style-id="cinema"] .style-card-view').click();dialog.locator('[aria-label="风格提示词"]').fill('电影柔光，追加我自己的风格');dialog.get_by_role('button',name='应用到画风节点 ↗',exact=True).click();assert style.locator('textarea').input_value()=='电影柔光，追加我自己的风格'
    style.locator('[aria-label="选择画风"]').click();page.keyboard.press('Escape');page.locator('.style-atlas').wait_for(state='detached');assert page.locator('.style-atlas').count()==0
    style.locator('[aria-label="选择画风"]').click();page.set_viewport_size({'width':390,'height':844});dialog=page.locator('.style-atlas');dialog.locator('input[type="search"]').fill('水彩');assert dialog.locator('.style-atlas-card').count()==1;page.wait_for_timeout(300);page.screenshot(path=str(out/'pearl-style-mobile.png'))
    assert dialog.evaluate('(d)=>d.scrollWidth<=d.clientWidth')
    dialog.locator('.style-card-view').click();assert dialog.evaluate('(d)=>d.scrollWidth<=d.clientWidth');dialog.get_by_role('button',name='应用到画风节点 ↗',exact=True).click()
    assert not submissions and not errors,(submissions,errors)
    (out/'result.json').write_text(json.dumps({'passed':True,'checks':['18 original previews','categories','search and empty state','details','restore default','apply','save reopen','selected style','cancel','undo','custom prompt','Escape','mobile gallery and details','no generation side effects'],'errors':errors},ensure_ascii=False,indent=2),encoding='utf-8')
    browser.close()
print('CANVAS_STYLE_UI_PASS')
