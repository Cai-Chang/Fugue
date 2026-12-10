"""Exercise project entry and typography against isolated real APIs, without inference."""
import asyncio,json,os,sys,tempfile
from pathlib import Path
from urllib.parse import urlsplit
root=Path(__file__).resolve().parents[1];out=root/'runtime/music-entry-ui';out.mkdir(exist_ok=True)
os.environ['MUSIC_DATA']=tempfile.mkdtemp(prefix='data-',dir=out);os.environ['MUSIC_ADMIN_PASSWORD']='music-entry-fixture-password'
sys.path[:0]=[str(root),str(root.parent/'.tools'),str(root.parent/'.tools-web-check')]
from fastapi.testclient import TestClient
from app.main import app
from app import video_backend
from playwright.sync_api import sync_playwright
async def idle(*args):await asyncio.sleep(3600)
video_backend.worker=idle
with TestClient(app) as client:
    client.headers.update({'X-Music-Client':'web'});client.post('/api/v1/register',json={'username':'music_entry_demo','password':'music-entry-fixture-password'}).raise_for_status()
    errors=[]
    def handler(route):
        url=urlsplit(route.request.url);headers={k:v for k,v in route.request.headers.items() if k in ['content-type','x-music-client']}
        r=client.request(route.request.method,url.path+('?' +url.query if url.query else ''),content=route.request.post_data_buffer,headers=headers)
        route.fulfill(status=r.status_code,body=r.content,headers={k:v for k,v in r.headers.items() if k.lower() not in ['content-length','transfer-encoding','content-encoding','set-cookie']})
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',headless=True)
        page=browser.new_page(viewport={'width':1600,'height':1100});page.route('**/*',handler);page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto('http://fugue.test/',wait_until='networkidle');page.locator('#workspace').wait_for(state='visible')
        assert page.locator('.fugue-sidebar #newProject').count()==0 and page.locator('main .music-new-project-card').count()==1
        assert page.locator('#firstProject').count()==0
        for selector in ['#workspace .hero-copy h2','#workspace .hero-copy p','#workspace .hero-signature','#workspace .music-entry-copy strong','#workspace .music-entry-copy small','#workspace .studio-private']:
            assert page.locator(selector).evaluate('(e)=>getComputedStyle(e).color')=='rgb(17, 17, 17)',selector
        assert page.locator('#newProject').bounding_box()['height']<125
        page.screenshot(path=str(out/'music-home-desktop.png'),full_page=True)
        page.locator('#newProject').click();page.locator('#projectDialog').wait_for(state='visible');assert page.locator('#projectName').evaluate('(e)=>document.activeElement===e')
        assert page.locator('#projectDialog label').evaluate('(e)=>getComputedStyle(e).color')=='rgb(17, 17, 17)'
        assert page.locator('#projectDialog .primary').evaluate('(e)=>getComputedStyle(e).color')=='rgb(255, 255, 255)'
        page.screenshot(path=str(out/'new-project-dialog.png'))
        page.locator('#projectName').fill('风会回答 · 新建项目验收');page.get_by_role('button',name='创建项目',exact=True).click();page.wait_for_function("document.querySelector('#projectTitle').textContent.includes('新建项目验收')")
        assert len(client.get('/api/v1/projects').json())==1 and page.locator('#newProject').is_visible()
        assert page.locator('#lyrics').evaluate('(e)=>getComputedStyle(e).color')=='rgb(17, 17, 17)'
        assert page.locator('#generate').evaluate('(e)=>getComputedStyle(e).color')=='rgb(255, 255, 255)'
        page.screenshot(path=str(out/'music-project-desktop.png'),full_page=True)
        page.locator('#newProject').click();page.locator('#closeDialog').click();assert len(client.get('/api/v1/projects').json())==1
        for width,name in [(390,'mobile'),(320,'narrow')]:
            page.set_viewport_size({'width':width,'height':844});assert page.evaluate('document.documentElement.scrollWidth<=innerWidth');page.screenshot(path=str(out/('music-project-'+name+'.png')),full_page=True)
        page.goto('http://fugue.test/?new=music',wait_until='networkidle');page.locator('#projectDialog').wait_for(state='visible');page.locator('#closeDialog').click()
        projects=client.get('/api/v1/projects').json();first=projects[0]
        second=client.post('/api/v1/projects',json={'name':'第二个项目 · 切换验收'}).json()
        page.goto('http://fugue.test/',wait_until='networkidle')
        assert page.locator('.fugue-sidebar #projects').count()==0
        page.locator('#musicProjectSelect').select_option(second['id']);page.wait_for_function("document.querySelector('#projectTitle').textContent==='第二个项目 · 切换验收'")
        page.locator('#musicProjectSelect').select_option(first['id']);page.wait_for_function("document.querySelector('#projectTitle').textContent.includes('新建项目验收')")
        page.goto('http://fugue.test/?project='+second['id'],wait_until='networkidle');assert page.locator('#projectTitle').text_content()=='第二个项目 · 切换验收'
        for path in ['/video.html','/video-history.html','/canvas.html']:
            page.goto('http://fugue.test'+path,wait_until='networkidle');assert page.locator('.fugue-sidebar #newProject').count()==0
        assert not errors,errors
        (out/'result.json').write_text(json.dumps({'passed':True,'isolated_fixture':True,'checks':['no sidebar creation button','main area compact entry','primary dark music text','white action labels retained','dialog and focus','real project creation','entry remains after selecting project','cancel safe','mobile widths','deep link preserved','shared sidebar pages no errors'],'errors':errors},ensure_ascii=False,indent=2),encoding='utf-8');browser.close()
print('MUSIC_ENTRY_UI_PASS')
