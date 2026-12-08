"""Capture the current UI with synthetic data; never contacts a deployed server.

Optional tools: pip install playwright && playwright install chromium
Set FUGUE_BROWSER_EXECUTABLE to use an existing compatible browser.
"""
import os
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright

root=Path(__file__).resolve().parents[1]
static=root/'app/static'
out=root/'docs/images'
out.mkdir(parents=True,exist_ok=True)
state={'authenticated':False}
lyrics='[Verse 1]\n晚风轻轻穿过街角\n把今天的心事慢慢吹散\n留一盏灯给远方的人\n也留一个梦给明天\n\n[Chorus]\n让这一刻被听见\n让每个愿望都有回响'
score={'schema_version':1,'ppq':480,'bpm':72,'key':'C Major','meter':[4,4],'notes':[],'chords':[],'sections':[],'issues':[],'title':'晚风有回响','lyrics':lyrics}
def handle(route):
    path=urlsplit(route.request.url).path
    if path.startswith('/api/v1'):
        key=path[7:]
        if not state['authenticated']:
            route.fulfill(status=401,json={'detail':'请登录'});return
        data={'/me':{'username':'demo','role':'user'},'/projects':[{'id':'demo-project','name':'灵感随记'}],'/projects/demo-project':{'name':'灵感随记','versions':[{'id':'demo-version','created':1,'confirmed':0,'content':score}],'assets':[],'jobs':[]},'/status':{'ace_ready':False,'yue2':{'ready':False,'enabled':False,'reason':'界面演示，未连接生成服务'}}}.get(key,{})
        route.fulfill(json=data);return
    file=static/('index.html' if path=='/' else path.lstrip('/'))
    if file.is_file():route.fulfill(path=str(file))
    else:route.fulfill(status=404,body='')

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True,executable_path=os.environ.get('FUGUE_BROWSER_EXECUTABLE') or None)
    page=browser.new_page(viewport={'width':1600,'height':1000},reduced_motion='reduce')
    page.route('**/*',handle)
    errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto('http://fugue-preview.test/')
    page.locator('#login').wait_for(state='visible')
    page.screenshot(path=str(out/'login.png'))
    page.set_viewport_size({'width':390,'height':900})
    page.locator('#registerTab').click()
    page.screenshot(path=str(out/'register-mobile.png'),full_page=True)
    state['authenticated']=True
    page.set_viewport_size({'width':1600,'height':1100})
    page.goto('http://fugue-preview.test/')
    page.locator('#editor').wait_for(state='visible')
    page.locator('#engine').select_option('yue2')
    page.locator('#yue2Mode').select_option('lyrics_full')
    page.screenshot(path=str(out/'music-studio.png'))
    page.goto('http://fugue-preview.test/video.html')
    page.wait_for_function("document.getElementById('account').textContent==='demo'")
    page.locator('#videoPrompt').fill('日落时分的海边，暖色阳光洒在起伏的海面。镜头缓缓向前推进，海风轻轻吹动白色窗帘，温柔、自然的电影光影。')
    page.screenshot(path=str(out/'video-studio.png'))
    page.locator('#ratioTrigger').click()
    page.wait_for_function('document.getElementById("ratioPopover").style.left!==""')
    page.locator('#ratioPopover').screenshot(path=str(out/'video-ratio.png'))
    page.keyboard.press('Escape')
    page.locator('#durationTrigger').click()
    page.wait_for_function('document.getElementById("durationPopover").style.left!==""')
    page.locator('#durationNumber').fill('23')
    page.locator('#durationPopover').screenshot(path=str(out/'video-duration.png'))
    assert not errors,errors
    browser.close()
print('Captured six UI screenshots using synthetic data')
