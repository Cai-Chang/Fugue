"""Credential-free browser acceptance for real canvas UI with simulated queue."""
import json,sys,copy,io
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root.parent/'.tools-web-check'))
from playwright.sync_api import sync_playwright
from PIL import Image
out=root/'runtime/canvas-tools-check';out.mkdir(parents=True,exist_ok=True)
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
share_headers=[];imported=[];share_active=False
sid='d'*32;secret='t'*43

def route(r):
    global share_active
    from urllib.parse import urlsplit
    path=urlsplit(r.request.url).path
    if path=='/api/v1/studio/canvases/fixture/share':
        if r.request.method=='GET':r.fulfill(json={'active':share_active,'share':{'expires':1900000000} if share_active else None});return
        if r.request.method=='POST':assert r.request.post_data_json['version']==state['version'];share_active=True;r.fulfill(status=201,json={'url':'/canvas-share.html#'+sid+'.'+secret,'expires':1900000000,'read_only':True});return
        share_active=False;r.fulfill(json={'ok':True});return
    if path=='/api/v1/studio/canvas-imports':imported.append(r.request.post_data_buffer);r.fulfill(status=201,json={'id':'imported','warnings':['参考图片未包含在文件内']});return
    if path=='/api/v1/canvas-shares/'+sid:
        assert r.request.headers.get('x-canvas-share')==secret
        share_headers.append(True);r.fulfill(json={'title':'只读分享验收','expires':1900000000,'read_only':True,'document':{'nodes':[{'id':'note','kind':'note','x':0,'y':0,'width':300,'text':'共享故事，不可编辑'},{'id':'picture','kind':'image','x':430,'y':0,'width':300,'shared_media':path+'/assets/picture'}],'edges':[{'id':'e','source':'note','target':'picture'}]}});return
    if path=='/api/v1/canvas-shares/'+sid+'/assets/picture':
        assert r.request.headers.get('x-canvas-share')==secret
        b=io.BytesIO();Image.new('RGB',(320,180),'#c4b9a3').save(b,'PNG');r.fulfill(content_type='image/png',body=b.getvalue());return
    original_route(r)

with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',headless=True)
    page=browser.new_page(viewport={'width':1600,'height':1100});page.on('pageerror',lambda e:errors.append(str(e)));page.route('**/*',route)
    page.goto('http://fugue.test/canvas.html?id=fixture');page.wait_for_function("document.querySelector('#canvasSaveStatus').textContent==='已保存到云端'");page.wait_for_timeout(150)
    assert page.locator('#dramaGuide').is_hidden();page.locator('#toggleDramaGuide').click();assert page.locator('.drama-step').count()==5
    bar=page.locator('#dramaGuide').bounding_box();tools=page.locator('.canvas-stage-tools').bounding_box()
    page.locator('#dramaStepAction').click();page.locator('.style-atlas').wait_for();page.locator('.style-atlas-close').click();page.locator('.style-atlas').wait_for(state='detached')
    page.get_by_role('button',name='第2步：输入故事',exact=True).click();page.locator('#dramaStepAction').click();page.locator('[data-kind="note"] textarea').fill('傍晚的校园，纸飞机掠过操场。')
    page.get_by_role('button',name='第3步：生成分镜',exact=True).click();page.locator('#dramaStepAction').click();assert page.locator('[data-kind="image_generator"]').count()==1 and page.locator('.workflow-edge').count()==2
    bar=page.locator('#dramaGuide').bounding_box();tools=page.locator('.canvas-stage-tools').bounding_box()
    for _ in range(3):page.locator('#zoomCanvasOut').click()
    after=page.locator('#dramaGuide').bounding_box();t2=page.locator('.canvas-stage-tools').bounding_box();assert abs(after['width']-bar['width'])<1 and abs(after['height']-bar['height'])<1 and abs(t2['width']-tools['width'])<1
    page.get_by_role('button',name='第5步：合并成片',exact=True).click();assert '尚未接入' in page.locator('#dramaStepDescription').inner_text()
    page.locator('#hideDramaGuide').click();assert page.locator('#dramaGuide').is_hidden();page.locator('#toggleDramaGuide').click();assert page.locator('#dramaGuideCount').inner_text()=='5/5'
    page.locator('#skipDramaGuide').click();page.locator('#saveCanvas').click();page.wait_for_function("document.querySelector('#canvasSaveStatus').textContent==='已保存到云端'");assert state['document']['guide']['skipped'] and not state['document']['guide']['open']
    page.reload();page.locator('#toggleDramaGuide').wait_for();page.wait_for_timeout(150);assert page.locator('#dramaGuide').is_hidden();page.locator('#toggleDramaGuide').click();assert page.locator('#dramaGuideCount').inner_text()=='5/5'
    page.get_by_role('button',name='第1步：选择画风',exact=True).click();page.locator('#fitCanvas').click();page.screenshot(path=str(out/'desktop-guide.png'))
    page.locator('#shareCanvas').click();page.locator('.canvas-tools-dialog').wait_for();page.get_by_role('button',name='生成并复制链接',exact=True).click();page.locator('.canvas-share-url').wait_for(state='visible');assert '#'+sid+'.' in page.locator('.canvas-share-url').input_value();page.screenshot(path=str(out/'share-dialog.png'));page.get_by_role('button',name='撤销分享',exact=True).click();page.wait_for_function("document.querySelector('.canvas-share-status').textContent.includes('已撤销')");page.locator('.canvas-tools-dialog [aria-label="关闭"]').click();page.locator('.canvas-tools-dialog').wait_for(state='detached')
    page.locator('#importCanvasFile').set_input_files({'name':'canvas.json','mimeType':'application/json','buffer':json.dumps({'title':'导入测试','document':state['document']}).encode()});page.get_by_role('link',name='打开导入画布 ↗',exact=True).wait_for();assert len(imported)==1 and page.get_by_role('link',name='打开导入画布 ↗',exact=True).get_attribute('href').endswith('id=imported');assert state['id']=='fixture';page.locator('.canvas-tools-dialog [aria-label="关闭"]').click();page.locator('.canvas-tools-dialog').wait_for(state='detached')
    page.set_viewport_size({'width':390,'height':844});page.screenshot(path=str(out/'mobile-guide.png'));assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    reader=browser.new_page(viewport={'width':1440,'height':1000});reader.on('pageerror',lambda e:errors.append(str(e)));reader.route('**/*',route);reader.goto('http://fugue.test/canvas-share.html#'+sid+'.'+secret);reader.locator('.shared-node img').wait_for();assert reader.locator('textarea,input').count()==0 and reader.locator('.shared-node').count()==2 and share_headers;reader.locator('#shareZoomOut').click();reader.locator('#shareFit').click();reader.screenshot(path=str(out/'readonly-share.png'))
    assert not errors and not submissions,(errors,submissions)
    (out/'result.json').write_text(json.dumps({'passed':True,'checks':['five steps','open hide skip reopen','saved guide state','fixed size under zoom','step actions and node connections','unavailable steps labelled','share create copy revoke','import new canvas with warnings','mobile layout','anonymous read-only share and scoped image headers'],'errors':errors},ensure_ascii=False,indent=2),encoding='utf-8');browser.close()
print('CANVAS_TOOLS_UI_PASS')
