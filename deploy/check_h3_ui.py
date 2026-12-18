"""Fixture-backed upload, @ mention, role, draft and task interaction checks."""
import base64,json,sys
from pathlib import Path
from urllib.parse import urlsplit
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root.parent/'.tools-web-check'));sys.path.insert(0,str(root.parent/'.tools'));sys.path.insert(0,str(root))
from app.video_references import infer_bindings
from types import SimpleNamespace
from fastapi import HTTPException
from playwright.sync_api import sync_playwright
out=root/'runtime/h3-ui-check';out.mkdir(parents=True,exist_ok=True)
image=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a5WQAAAAASUVORK5CYII=')
model={'id':'minimax-h3-int8','name':'MiniMax H3 · INT8','ready':True,'ratios':['16:9','9:16','1:1','4:3','3:4'],'resolutions':['480P','768P','1080P','2K'],'default_resolution':'768P','highres_ready':True,'duration_min':5,'duration_max':15}
uploads=[];submitted=[];jobs=[];deleted=[];fail_delete=False
def handle(route):
    path=urlsplit(route.request.url).path
    if path.startswith('/api/v1/video/references/'):
        if route.request.method=='DELETE':
            if fail_delete:route.fulfill(status=503,json={'detail':'暂时不可用'})
            else:deleted.append(path.rsplit('/',1)[-1]);route.fulfill(json={'removed':True,'retained_for_history':False})
            return
        route.fulfill(body=image,content_type='image/png');return
    if path=='/api/v1/video/references':
        aid=f'{len(uploads)+1:032x}';uploads.append(aid);route.fulfill(status=201,json={'id':aid,'name':'参考图.png'});return
    if path=='/api/v1/video/models':route.fulfill(json={'models':[model],'ready':True});return
    if path=='/api/v1/video/interpret':
        body=route.request.post_data_json
        try:
            bindings=infer_bindings(body['prompt'],[SimpleNamespace(**ref) for ref in body['references']]);route.fulfill(json={'bindings':bindings,'unused':[]})
        except HTTPException as error:route.fulfill(status=error.status_code,json={'detail':error.detail})
        return
    if path=='/api/v1/video/jobs':
        if route.request.method=='POST':
            body=route.request.post_data_json;submitted.append(body);jobs[:]=[{'id':'a'*32,'state':'queued','stage':'等待生成','progress':0,'error':None,**body}];route.fulfill(status=202,json={'id':'a'*32})
        else:route.fulfill(json=jobs)
        return
    if path.endswith('/cancel'):
        jobs[0].update(state='canceled',stage='已取消');route.fulfill(json={'ok':True});return
    if path.startswith('/api/'):
        route.fulfill(json={'username':'ui_demo','role':'user'} if path.endswith('/me') else []);return
    file=root/'app/static'/('index.html' if path=='/' else path.lstrip('/'))
    if file.is_file():route.fulfill(path=str(file))
    else:route.fulfill(status=404,body='')
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',headless=True)
    page=browser.new_page(viewport={'width':1440,'height':1100});page.route('**/*',handle)
    errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto('http://fugue.test/video.html');page.wait_for_function('document.getElementById("durationRange").max==="15"')
    page.locator('#ratioTrigger').click()
    for resolution in ['480P','768P','1080P','2K']:
        option=page.locator('[data-resolution="'+resolution+'"]');assert option.is_visible() and option.is_enabled()
        option.click();assert page.locator('#videoResolution').input_value()==resolution
    page.locator('[data-resolution="768P"]').click()
    page.keyboard.press('Escape')
    page.locator('#referenceImage').set_input_files([{'name':f'图{i}.png','mimeType':'image/png','buffer':image} for i in range(3)])
    page.locator('.h3-reference-card').nth(2).wait_for()
    assert page.locator('.h3-reference-card select').count()==0
    page.locator('#videoPrompt').fill('@')
    page.locator('#referenceMentions [data-mention="图3"]').click()
    assert page.locator('#videoPrompt').input_value()=='@图3 '
    page.locator('#videoPrompt').fill('@图1作为首帧，@图3中的人物在池塘边站立，结尾以@图2为尾帧')
    page.locator('#saveDraft').click()
    page.on('dialog',lambda dialog:dialog.accept())
    page.locator('#newIdea').click();assert page.locator('.h3-reference-card').count()==0
    page.locator('.draft-row button').first.click();assert page.locator('.h3-reference-card').count()==3
    page.wait_for_function('document.getElementById("referenceBindingStatus").textContent.includes("图2 尾帧")')
    # Deletion must reach the server before the visible card is removed.
    fail_delete=True
    page.get_by_role('button',name='移除图2',exact=True).click()
    page.wait_for_function('document.getElementById("notice").textContent.includes("移除失败")')
    assert page.locator('.h3-reference-card').count()==3 and not deleted
    fail_delete=False
    page.get_by_role('button',name='移除图2',exact=True).click()
    page.wait_for_function('document.querySelectorAll(".h3-reference-card").length===2')
    assert deleted==[uploads[1]]
    assert '@图2' not in page.locator('#videoPrompt').input_value()
    assert page.locator('.reference-tag').all_text_contents()==['@图1','@图3']
    page.locator('#referenceImage').set_input_files({'name':'替换.png','mimeType':'image/png','buffer':image})
    page.wait_for_function('document.querySelectorAll(".h3-reference-card").length===3')
    assert page.locator('.reference-tag').all_text_contents()==['@图1','@图2','@图3']
    assert page.locator('.h3-reference-card img').nth(1).get_attribute('src').endswith(uploads[3])
    page.get_by_role('button',name='放大查看图2').click()
    assert page.locator('#referenceLightbox').is_visible()
    assert page.locator('#referenceLightbox>img').get_attribute('src').endswith(uploads[3])
    page.keyboard.press('Escape');assert not page.locator('#referenceLightbox').is_visible()
    page.locator('#videoPrompt').fill('@图1作为首帧，@图2中的人物在池塘边站立，结尾以@图3为尾帧')
    page.locator('#generateVideo').click();page.wait_for_function('document.querySelectorAll(".version-card").length===1')
    assert submitted[0]['references']==[{'asset_id':uploads[0],'tag':'图1'},{'asset_id':uploads[3],'tag':'图2'},{'asset_id':uploads[2],'tag':'图3'}]
    assert uploads[1] not in json.dumps(submitted[0])
    page.get_by_role('button',name='取消任务',exact=True).click();page.wait_for_function('document.querySelector(".result-state").textContent==="已取消"')
    page.locator('#videoPrompt').fill('未上传的@图9');page.locator('#generateVideo').click();assert len(submitted)==1
    page.locator('#videoPrompt').fill('@图1作为首帧，@图3中的人物在池塘边站立，结尾以@图2为尾帧')
    for width,height,name in [(1440,1100,'desktop'),(390,844,'mobile'),(320,780,'narrow')]:
        page.set_viewport_size({'width':width,'height':height});page.evaluate('window.scrollTo(0,0)')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),width
        page.screenshot(path=str(out/(name+'.png')),full_page=True)
    assert not errors,errors
    browser.close()
print('H3_UI_PASS')
