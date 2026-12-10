"""Download text hitboxes against real isolated media routes."""
import asyncio,json,os,sys,tempfile
from pathlib import Path
from urllib.parse import urlsplit
root=Path(__file__).resolve().parents[1];out=root/'runtime/canvas-download-ui';out.mkdir(exist_ok=True)
os.environ['MUSIC_DATA']=tempfile.mkdtemp(prefix='data-',dir=out);os.environ['MUSIC_ADMIN_PASSWORD']='download-fixture-password'
sys.path[:0]=[str(root),str(root/'tests'),str(root.parent/'.tools'),str(root.parent/'.tools-web-check')]
from fastapi.testclient import TestClient
from app.main import app
from app import video_backend
from test_studio_workspace import upload
from test_gallery import completed
from playwright.sync_api import sync_playwright
async def idle(*args):await asyncio.sleep(3600)
video_backend.worker=idle
with TestClient(app) as client:
    client.headers.update({'X-Music-Client':'web'});client.post('/api/v1/register',json={'username':'download_demo','password':'download-fixture-password'}).raise_for_status()
    image=upload(client);imagejob,_=completed(client);videojob,_=completed(client,'video')
    cid=client.post('/api/v1/studio/canvases',json={'title':'下载点击区域验收'}).json()['id']
    doc={'nodes':[{'id':'image','kind':'image','resource':image['key'],'x':0,'y':40,'width':300,'height':300},
      {'id':'generated','kind':'image_generator','resource':'generated:'+imagejob,'x':370,'y':40,'width':380,'height':650,'text':'测试画面'},
      {'id':'video','kind':'video_generator','resource':'generated:'+videojob,'x':820,'y':40,'width':460,'height':380,'text':'测试视频'}]}
    client.put('/api/v1/studio/canvases/'+cid,json={'title':'下载点击区域验收','version':0,'document':doc}).raise_for_status();errors=[];downloads=[];download_requests=[]
    def handler(route):
        url=urlsplit(route.request.url)
        if 'download=true' in url.query:download_requests.append(url.path)
        headers={k:v for k,v in route.request.headers.items() if k in ['content-type','x-music-client']};r=client.request(route.request.method,url.path+('?' +url.query if url.query else ''),content=route.request.post_data_buffer,headers=headers)
        route.fulfill(status=r.status_code,body=r.content,headers={k:v for k,v in r.headers.items() if k.lower() not in ['content-length','transfer-encoding','content-encoding','set-cookie']})
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',headless=True)
        page=browser.new_page(viewport={'width':1850,'height':1200},accept_downloads=True);page.route('**/*',handler);page.on('pageerror',lambda e:errors.append(str(e)));page.on('download',lambda d:downloads.append(d.suggested_filename))
        page.goto('http://fugue.test/canvas.html?id='+cid,wait_until='networkidle');page.locator('#closeWorkflowPanel').click();page.locator('#fitCanvas').click()
        for selector in ['[data-node-id=image] .canvas-node-download','[data-node-id=generated] .workflow-output a','[data-node-id=video] .canvas-video-download']:
            link=page.locator(selector);link.wait_for(state='visible');card=link.locator('xpath=ancestor::article[1]');rect=link.bounding_box();box=card.bounding_box()
            assert rect['width']<box['width']*.5,(selector,rect,box)
            assert link.evaluate('(e)=>{const r=document.createRange();r.selectNodeContents(e);return Math.abs(e.getBoundingClientRect().width-r.getBoundingClientRect().width)<2}')
            x=box['x']+box['width']*.25;y=rect['y']+rect['height']/2
            assert page.evaluate('([x,y])=>!document.elementFromPoint(x,y)?.closest("a")',[x,y])
            before=len(downloads);requests=len(download_requests);page.mouse.click(x,y);page.wait_for_timeout(150);assert len(downloads)==before and len(download_requests)==requests
            with page.expect_download() as info:link.click()
            assert info.value.suggested_filename and len(download_requests)==requests+1
        assert len(downloads)==3 and not errors,errors
        page.screenshot(path=str(out/'download-links-desktop.png'),full_page=True)
        (out/'result.json').write_text(json.dumps({'passed':True,'checks':['reference image blank safe','generated image blank safe','generated video blank safe','anchors match text width','actual text starts download','three real authenticated downloads'],'errors':errors},ensure_ascii=False,indent=2),encoding='utf-8');browser.close()
print('CANVAS_DOWNLOAD_HITBOX_UI_PASS')
