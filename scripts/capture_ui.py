"""Capture the current UI with synthetic data; never contacts a deployed server.

Optional tools: pip install playwright && playwright install chromium
Set FUGUE_BROWSER_EXECUTABLE to use an existing compatible browser.
"""
import os
from pathlib import Path
from urllib.parse import urlsplit
from urllib.parse import parse_qs
from playwright.sync_api import sync_playwright

root=Path(__file__).resolve().parents[1]
static=root/'app/static'
out=root/'docs/images'
out.mkdir(parents=True,exist_ok=True)
state={'authenticated':False}
model={'id':'minimax-h3-int8','name':'MiniMax H3 · INT8','ready':True,'ratios':['16:9','9:16','1:1','4:3','3:4'],'resolutions':['480P','768P'],'duration_min':5,'duration_max':15}
refs=[{'asset_id':f'{i:032x}','tag':'图'+str(i),'name':'界面示意图'+str(i)+'.png'} for i in range(1,4)]
prompt='@图1作为首帧，保持@图2中角色的外观，镜头缓缓向海面移动，最后以@图3为尾帧。'
jobs=[{'id':f'{10+i:032x}','state':'succeeded','stage':'生成完成','error':None,'progress':100,'created':1796745600+i,'updated':1796745600+i,'prompt':text,'model':'minimax-h3-int8','ratio':'16:9','resolution':'768P','duration':5,'seed':42+i,'references':[{**ref,'role':role} for ref,role in zip(refs,['first','reference','last'])]} for i,text in enumerate([prompt,'傍晚的海岸，暖色阳光洒在起伏的海面。','清晨的森林，镜头缓缓穿过树叶与薄雾。'])]

def illustration(label):
    # Original schematic artwork for UI documentation, not a model output.
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="960" height="540" viewBox="0 0 960 540"><defs><linearGradient id="sky" x2="0" y2="1"><stop stop-color="#b8d6e3"/><stop offset="1" stop-color="#f3d9c5"/></linearGradient></defs><rect width="960" height="540" fill="url(#sky)"/><circle cx="700" cy="175" r="55" fill="#fff3ce"/><path d="M0 300 Q240 270 480 303 T960 300 V540 H0Z" fill="#91b6bf"/><path d="M0 395 Q350 360 960 410 V540 H0Z" fill="#d7c7b0"/><path d="M0 460 Q420 390 960 510 V540 H0Z" fill="#c0ac96"/><text x="35" y="505" fill="#5b6870" font-size="22" font-family="sans-serif">{label} · UI DEMO</text></svg>'''
lyrics='[Verse 1]\n晚风轻轻穿过街角\n把今天的心事慢慢吹散\n留一盏灯给远方的人\n也留一个梦给明天\n\n[Chorus]\n让这一刻被听见\n让每个愿望都有回响'
score={'schema_version':1,'ppq':480,'bpm':72,'key':'C Major','meter':[4,4],'notes':[],'chords':[],'sections':[],'issues':[],'title':'晚风有回响','lyrics':lyrics}
def handle(route):
    path=urlsplit(route.request.url).path
    if path.startswith('/api/v1'):
        key=path[7:]
        if not state['authenticated']:
            route.fulfill(status=401,json={'detail':'请登录'});return
        if key.startswith('/video/references/') or key.endswith('/poster'):
            route.fulfill(body=illustration('Fugue'),content_type='image/svg+xml');return
        if key.endswith('/output'):route.fulfill(status=204);return
        if key=='/video/models':route.fulfill(json={'models':[model],'ready':True});return
        if key=='/video/jobs':route.fulfill(json=[]);return
        if key=='/video/interpret':route.fulfill(json={'bindings':[{**ref,'role':role} for ref,role in zip(refs,['first','reference','last'])],'unused':[]});return
        if key=='/video/history':
            running=parse_qs(urlsplit(route.request.url).query).get('state')==['running']
            route.fulfill(json={'items':[] if running else jobs[::-1],'total':0 if running else len(jobs),'limit':24,'offset':0});return
        if key.startswith('/video/jobs/'):
            jid=key.split('/')[3];route.fulfill(json=next((job for job in jobs if job['id']==jid),{}));return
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
    page.wait_for_function('document.getElementById("durationRange").max==="15"')
    page.locator('#videoPrompt').fill(prompt)
    page.evaluate('(refs)=>window.restoreVideoReferences(refs)',refs)
    page.wait_for_function('document.getElementById("referenceBindingStatus").textContent.includes("图3 尾帧")')
    page.locator('#pageTitle').click()
    page.screenshot(path=str(out/'video-studio.png'))
    page.get_by_role('button',name='放大查看图2').click()
    page.locator('#referenceLightbox>img').evaluate('(image)=>image.decode()')
    page.screenshot(path=str(out/'video-reference.png'))
    page.keyboard.press('Escape')
    page.locator('#ratioTrigger').click()
    page.wait_for_function('document.getElementById("ratioPopover").style.left!==""')
    page.locator('#ratioPopover').screenshot(path=str(out/'video-ratio.png'))
    page.keyboard.press('Escape')
    page.locator('#durationTrigger').click()
    page.wait_for_function('document.getElementById("durationPopover").style.left!==""')
    page.locator('#durationNumber').fill('12')
    page.locator('#durationPopover').screenshot(path=str(out/'video-duration.png'))
    page.keyboard.press('Escape')
    page.evaluate('(job)=>videoIteration.open(job.id)',jobs[0])
    page.locator('#videoPreview video').wait_for()
    page.locator('#videoPreview video').evaluate('(video)=>{video.removeAttribute("src");video.load()}')
    page.locator('#videoResults').screenshot(path=str(out/'video-preview.png'))
    page.goto('http://fugue-preview.test/video-history.html')
    page.locator('.history-card').nth(2).wait_for()
    page.screenshot(path=str(out/'video-history.png'))
    assert not errors,errors
    browser.close()
print('Captured nine UI screenshots using synthetic data')
