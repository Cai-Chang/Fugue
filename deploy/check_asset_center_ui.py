"""Asset lifecycle in the browser against isolated real APIs; no inference or real user files."""
import asyncio,json,os,sys,tempfile
from pathlib import Path
from urllib.parse import urlsplit
root=Path(__file__).resolve().parents[1];out=root/'runtime/asset-center-ui';out.mkdir(exist_ok=True)
os.environ['MUSIC_DATA']=tempfile.mkdtemp(prefix='data-',dir=out);os.environ['MUSIC_ADMIN_PASSWORD']='asset-fixture-password'
sys.path[:0]=[str(root),str(root/'tests'),str(root.parent/'.tools'),str(root.parent/'.tools-web-check')]
from fastapi.testclient import TestClient
from app.main import app,db
from app import video_backend
from test_gallery import completed
from test_asset_center import music
from playwright.sync_api import sync_playwright
async def idle(*args):await asyncio.sleep(3600)
video_backend.worker=idle
with TestClient(app) as client:
    client.headers.update({'X-Music-Client':'web'});client.post('/api/v1/register',json={'username':'asset_browser_demo','password':'asset-fixture-password'}).raise_for_status()
    image,imagepath=completed(client);video,videopath=completed(client,'video');aid,audiopath,pid,jid=music(client)
    errors=[]
    def handler(route):
        url=urlsplit(route.request.url);headers={k:v for k,v in route.request.headers.items() if k in ['content-type','x-music-client']}
        r=client.request(route.request.method,url.path+('?' +url.query if url.query else ''),content=route.request.post_data_buffer,headers=headers)
        route.fulfill(status=r.status_code,body=r.content,headers={k:v for k,v in r.headers.items() if k.lower() not in ['content-length','transfer-encoding','content-encoding','set-cookie']})
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',headless=True)
        page=browser.new_page(viewport={'width':1550,'height':1050});page.route('**/*',handler);page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept())
        page.goto('http://fugue.test/assets.html',wait_until='networkidle');page.wait_for_function("document.querySelector('#assetCount').textContent==='3 项资产'")
        assert page.locator('.asset-card').count()==3
        assert page.locator('.fugue-sidebar a[href="/assets.html"]').get_attribute('aria-current')=='page'
        assert page.locator('.asset-center h1').evaluate('(e)=>getComputedStyle(e).color')=='rgb(17, 17, 17)'
        page.screenshot(path=str(out/'asset-center-desktop.png'),full_page=True)
        page.locator('[data-asset-kind="music"]').click();page.wait_for_function("document.querySelector('#assetCount').textContent==='1 项资产'")
        assert page.locator('.asset-card a').count()==2 and page.get_by_role('link',name='下载MP3').count()==1
        assert '?download=true' in page.get_by_role('link',name='下载原始音频').get_attribute('href')
        page.locator('[data-asset-kind="image"]').click();page.locator('.asset-image-preview').wait_for();page.locator('.asset-image-preview').click();assert page.locator('#assetPreview').is_visible();page.locator('#assetPreviewClose').click()
        page.get_by_role('button',name='移入回收站',exact=True).click();page.locator('#assetEmpty').wait_for(state='visible');assert imagepath.exists()
        assert client.get('/api/v1/video/jobs/'+image+'/output').status_code==404
        page.locator('#assetTrash').click();page.locator('.asset-card').wait_for();assert page.get_by_role('button',name='恢复',exact=True).count()==1
        page.get_by_role('button',name='恢复',exact=True).click();page.locator('#assetEmpty').wait_for(state='visible')
        page.locator('#assetTrash').click();page.locator('.asset-card').wait_for();page.get_by_role('button',name='移入回收站',exact=True).click();page.locator('#assetEmpty').wait_for(state='visible');page.locator('#assetTrash').click();page.locator('.asset-card').wait_for()
        page.screenshot(path=str(out/'asset-center-trash.png'),full_page=True)
        page.get_by_role('button',name='永久删除',exact=True).click();page.locator('#assetEmpty').wait_for(state='visible');assert not imagepath.exists()
        page.locator('#assetTrash').click();page.locator('[data-asset-kind="all"]').click();page.wait_for_function("document.querySelector('#assetCount').textContent==='2 项资产'")
        page.locator('#assetSearch').fill('我的歌');page.wait_for_function("document.querySelector('#assetCount').textContent==='1 项资产'")
        for width in [390,320]:
            page.set_viewport_size({'width':width,'height':844});page.screenshot(path=str(out/f'asset-center-mobile-{width}.png'),full_page=True)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),page.evaluate("[...document.querySelectorAll('body *')].filter(e=>e.getBoundingClientRect().right>innerWidth+1).map(e=>[e.tagName,e.className,e.getBoundingClientRect().right]).slice(0,20)")
            assert page.locator('.fugue-sidebar a[href="/assets.html"]').is_visible()
        for path in ['/','/video.html','/video-history.html','/canvas.html']:
            page.set_viewport_size({'width':1550,'height':1050})
            page.goto('http://fugue.test'+path,wait_until='networkidle');assert page.locator('.fugue-sidebar a[href="/assets.html"]').count()==1
            assert page.locator('.fugue-sidebar .project-header, .fugue-sidebar #projects').count()==0
            assert '登录状态暂不可用' not in page.locator('#accountIdentity').text_content()
            assert page.locator('#assetTrashLink .nav-text').evaluate('(e)=>getComputedStyle(e).fontSize')==page.locator('.tool-nav a .nav-text').first.evaluate('(e)=>getComputedStyle(e).fontSize')
            page.locator('#assetTrashLink').click();page.wait_for_function("document.querySelector('#assetTitle')?.textContent==='资产回收站'");page.wait_for_load_state('networkidle')
            assert page.locator('#assetTrashLink').get_attribute('aria-current')=='page' and 'trash=1' in page.url
            assert page.locator('#assetTrash').text_content()=='返回我的资产'
            page.reload(wait_until='networkidle');assert page.locator('#assetTitle').text_content()=='资产回收站'
        assert not errors,errors
        (out/'result.json').write_text(json.dumps({'passed':True,'checks':['real APIs','three generated asset categories','MP3 and original download links','image preview','trash retains file and blocks legacy access','restore','permanent delete removes file','search','mobile 390 and 320','global navigation'],'errors':errors},ensure_ascii=False,indent=2),encoding='utf-8');browser.close()
print('ASSET_CENTER_UI_PASS')
