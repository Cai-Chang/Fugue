import base64
"""Capture the current UI with synthetic data; never contacts a deployed server.

Optional local sample: runtime/full-duo.mp4 supplies the posters.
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
model={'id':'minimax-h3-int8','name':'MiniMax H3 · INT8','ready':True,'ratios':['16:9','9:16','1:1','4:3','3:4'],'resolutions':['480P','768P','1080P','2K'],'duration_min':5,'duration_max':15}
refs=[{'asset_id':f'{i:032x}','tag':'图'+str(i),'name':'界面示意图'+str(i)+'.png'} for i in range(1,4)]
prompt='@图1作为首帧，保持@图2中角色的外观，镜头从古巷侧面绕到人物正面，最后以@图3为尾帧。'
jobs=[{'id':f'{10+i:032x}','state':'succeeded','stage':'生成完成','error':None,'progress':100,'created':1796745600+i,'updated':1796745600+i,'prompt':text,'model':'minimax-h3-int8','ratio':'16:9','resolution':'480P','duration':8,'kind':'video','url':'/api/v1/video/jobs/demo/output','seed':42,'references':[{**ref,'role':role} for ref,role in zip(refs,['first','reference','last'])]} for i,text in enumerate([prompt,'青石板路，古巷深处，人物缓缓走向牌坊。','雨后古巷，撑着纸伞的女子沿花墙漫步。'])]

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
        if key=='/gallery/posts':
            items=[dict(job,recipe=job,title=title,author='demo',poster='/api/v1/video/jobs/'+job['id']+'/poster') for job,title in zip(jobs,['古巷深处','侧影','雨后花墙'])]
            route.fulfill(json=dict(items=items,total=3,counts=dict(all=3,video=3,image=0)));return
        if key.startswith('/studio/canvases/demo/spatial/'):
            route.fulfill(json={'scene':{'objects':[{}]*8,'duration':8,'resolution':'720P'}});return
        if key=='/studio/canvases/demo':
            nodes=[dict(id='brief',kind='note',text='雨后，撑着油纸伞的女子沿青石小巷漫步。镜头从背面绕至侧面，最后在石牌坊前回望。',x=65,y=300,width=295,height=210),
                   dict(id='scene',kind='spatial',text='',x=65,y=570,width=295,height=200),
                   dict(id='film',kind='motion_finish',text='古城小巷漫步',x=490,y=315,width=420,height=420,resource='generated:demo',asset=dict(kind='video',url='/api/v1/video/jobs/demo/output')),
                   dict(id='end',kind='video_concat',text='',x=1020,y=360,width=290,height=300)]
            route.fulfill(json=dict(title='古巷漫步 · 运镜设计',version=1,document=dict(nodes=nodes,pan_x=0,pan_y=-100,zoom=1,edges=[dict(id=str(i),source=x,target=y) for i,(x,y) in enumerate([('brief','film'),('scene','film'),('film','end')])])));return
        if key.startswith('/studio/'):route.fulfill(json={'items':[]});return
        if key.endswith('/output') and demo.exists():route.fulfill(path=str(demo),content_type='video/mp4');return
        if key.endswith('/poster') and posters:
            route.fulfill(body=posters[int(key.split('/')[3],16)%3],content_type='image/png');return
        if key.startswith('/video/references/') and posters:
            route.fulfill(body=posters[int(key.split('/')[3],16)%3],content_type='image/png');return
        if key.startswith('/video/references/') or key.endswith('/poster'):
            route.fulfill(body=illustration('Fugue'),content_type='image/svg+xml');return
        if key.endswith('/output'):route.fulfill(status=204);return
        if key=='/video/models':route.fulfill(json={'models':[model,dict(model,id='qwen-image',kind='image',name='Qwen Image',resolutions=['1080P','2K'])],'ready':True});return
        if key=='/video/jobs':route.fulfill(json=[]);return
        if key=='/video/interpret':route.fulfill(json={'bindings':[{**ref,'role':role} for ref,role in zip(refs,['first','reference','last'])],'unused':[]});return
        if key=='/video/history' and 'commerce=true' in route.request.url:route.fulfill(json={'items':[],'total':0});return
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

demo=root/'runtime/full-duo.mp4'
posters=[]
with sync_playwright() as p:
    browser=p.chromium.launch(headless=True,executable_path=os.environ.get('FUGUE_BROWSER_EXECUTABLE') or None)
    page=browser.new_page(viewport={'width':1600,'height':1000},reduced_motion='reduce')
    page.set_default_timeout(6000);page.route('**/*',handle)
    errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    if demo.exists():
        page.set_content('<video muted></video>')
        page.locator('video').evaluate('(v,data)=>new Promise(ok=>{v.onloadeddata=()=>ok(true);v.src="data:video/mp4;base64,"+data})',base64.b64encode(demo.read_bytes()).decode())
        for t in [6.5,.3,3.8]:
            page.locator('video').evaluate('(v,t)=>new Promise(ok=>{v.onseeked=()=>ok(true);v.currentTime=t})',t)
            posters.append(page.locator('video').screenshot())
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
    page.locator('.published-card').nth(2).wait_for()
    page.locator('.published-card img').evaluate_all('els=>Promise.all(els.map(e=>{e.loading=\'eager\';return e.decode()}))')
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
    page.wait_for_timeout(900)
    page.locator('#videoResults').screenshot(path=str(out/'video-preview.png'))
    page.goto('http://fugue-preview.test/video-history.html')
    page.locator('.history-card').nth(2).wait_for()
    page.locator('.history-card img').evaluate_all('els=>Promise.all(els.map(e=>e.decode()))')
    page.screenshot(path=str(out/'video-history.png'))
    page.goto('http://fugue-preview.test/commerce.html',wait_until='networkidle')
    page.screenshot(path=str(out/'commerce.png'))
    page.goto('http://fugue-preview.test/canvas.html?id=demo',wait_until='domcontentloaded')
    page.locator('.canvas-node-header').first.wait_for()
    page.locator('#closeWorkflowPanel').click()
    page.locator('video').first.evaluate("(v)=>{v.removeAttribute('src');v.poster='/api/v1/video/jobs/0000000000000000000000000000000c/poster';v.load()}")
    page.wait_for_timeout(1200)
    page.screenshot(path=str(out/'creative-canvas.png'))
    assert not errors,errors
    browser.close()
