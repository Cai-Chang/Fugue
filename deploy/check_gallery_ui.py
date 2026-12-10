"""Isolated real API/database + browser checks; no model inference or production publishing."""
import asyncio,io,json,os,secrets,shutil,sys,tempfile,time,uuid
from pathlib import Path
from urllib.parse import urlsplit
root=Path(__file__).resolve().parents[1];out=root/'runtime/gallery-ui-check';out.mkdir(exist_ok=True)
os.environ['MUSIC_DATA']=tempfile.mkdtemp(prefix='data-',dir=out);os.environ['MUSIC_ADMIN_PASSWORD']='gallery-fixture-password'
sys.path[:0]=[str(root),str(root.parent/'.tools'),str(root.parent/'.tools-web-check')]
from fastapi.testclient import TestClient
from app.main import app,db,ROOT
from app import video_backend,image_backend
from PIL import Image,ImageDraw
from playwright.sync_api import sync_playwright
async def idle(*args):await asyncio.sleep(3600)
video_backend.worker=idle;video_backend.configured=lambda:True;image_backend.configured=lambda:True

with TestClient(app) as client:
    client.headers.update({'X-Music-Client':'web'});name='gallery_demo';password='gallery-fixture-password'
    client.post('/api/v1/register',json={'username':name,'password':password}).raise_for_status()
    with db() as con:uid=con.execute('SELECT id FROM users WHERE username=?',(name,)).fetchone()['id']
    def fixture(kind,title,index):
        jid=uuid.uuid4().hex;folder=ROOT/'video/jobs'/jid;folder.mkdir(parents=True);output=folder/('image.png' if kind=='image' else 'video.mp4')
        source=root/'runtime/canvas-workflow-check/actual-campus-image.png'
        if source.exists():im=Image.open(source).convert('RGB')
        else:im=Image.new('RGB',(848,480),'#c5cabb')
        if index>0:
            im=Image.new('RGB',(848,480),['#c5cabb','#e9d6b6','#becbd3'][index%3]);draw=ImageDraw.Draw(im);draw.ellipse((490,65,640,215),fill='#fff5d5');draw.polygon([(0,480),(0,300),(200,190),(430,320),(620,260),(848,390),(848,480)],fill='#728a7c')
        if kind=='image':im.save(output,'PNG')
        else:shutil.copyfile(root.parent/'验收交付/H3首尾帧与参考图联合输入_20261208/video.mp4',output);im.save(folder/'poster.jpg','JPEG')
        value={'kind':kind,'model':'qwen-image' if kind=='image' else 'minimax-h3-int8','prompt':title+'，温暖自然光，画面细腻。','ratio':'16:9','resolution':'480P' if kind=='image' else '768P','duration':5,'seed':208+index,'width':848,'height':480,'references':[]}
        with db() as con:con.execute('INSERT INTO video_jobs(id,user_id,state,stage,input,created,updated,output,progress) VALUES(?,?,?,?,?,?,?,?,?)',(jid,uid,'succeeded','生成完成',json.dumps(value,ensure_ascii=False),time.time()+index,time.time(),str(output),100))
        return jid,value
    first,first_recipe=fixture('image','校园傍晚，一架纸飞机飞过操场',0)
    second,_=fixture('image','晨光中的山林',1);third,_=fixture('video','林间慢镜头',2)
    posts=[];errors=[];submissions=[]
    def handler(route):
        url=urlsplit(route.request.url);headers={k:v for k,v in route.request.headers.items() if k in ['content-type','x-music-client']}
        if url.path=='/api/v1/video/jobs' and route.request.method=='POST':submissions.append(route.request.post_data_json)
        response=client.request(route.request.method,url.path+('?' +url.query if url.query else ''),content=route.request.post_data_buffer,headers=headers)
        route.fulfill(status=response.status_code,body=response.content,headers={k:v for k,v in response.headers.items() if k.lower() not in ['content-length','transfer-encoding','content-encoding','set-cookie']})
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',headless=True)
        page=browser.new_page(viewport={'width':1600,'height':1100});page.on('pageerror',lambda e:errors.append(str(e)));page.route('**/*',handler);page.on('dialog',lambda d:d.accept())
        page.goto('http://fugue.test/video.html',wait_until='networkidle');page.locator('#noInspiration').wait_for(state='visible');assert page.locator('.inspiration-card').count()==0
        page.locator('#galleryPublish').click();dialog=page.locator('.gallery-dialog');dialog.locator('[aria-label="选择已完成作品"]').select_option(first);dialog.locator('[aria-label="发布作品名称"]').fill('风中的纸飞机');dialog.locator('input[type=checkbox]').check();dialog.get_by_role('button',name='确认发布',exact=True).click();dialog.wait_for(state='detached');page.locator('.published-card').wait_for();assert client.get('/api/v1/gallery/posts').json()['total']==1
        for jid,title in [(second,'山林的一缕微光'),(third,'一段安静的慢镜头')]:
            r=client.post('/api/v1/gallery/posts',json={'job_id':jid,'title':title,'caption':'浏览器验收示例','acknowledged':True});r.raise_for_status();posts.append(r.json())
        page.reload(wait_until='networkidle');page.wait_for_function("document.querySelectorAll('.published-card').length===3");page.locator('#inspiration').scroll_into_view_if_needed();page.screenshot(path=str(out/'gallery-desktop.png'))
        page.locator('[data-gallery-kind=video]').click();page.wait_for_function("document.querySelectorAll('.published-card').length===1");assert '慢镜头' in page.locator('.published-card').inner_text();page.locator('.published-thumb').click();page.locator('.gallery-detail-media').wait_for();assert page.locator('.gallery-detail-media').evaluate('(e)=>e.tagName')=='VIDEO';page.locator('.gallery-dialog [aria-label="关闭作品弹窗"]').click();page.locator('.gallery-dialog').wait_for(state='detached')
        page.locator('[data-gallery-kind=all]').click();page.wait_for_function("document.querySelectorAll('.published-card').length===3");page.locator('#inspirationSearch').fill('纸飞机');page.wait_for_function("document.querySelectorAll('.published-card').length===1");page.locator('.published-thumb').click();page.locator('.gallery-parameters').wait_for();assert '208' in page.locator('.gallery-parameters').inner_text();page.screenshot(path=str(out/'gallery-detail.png'))
        assert not submissions;page.get_by_role('button',name='使用这份提示词和参数 ↗',exact=True).click();page.locator('.gallery-dialog').wait_for(state='detached');assert page.locator('#videoPrompt').input_value()==first_recipe['prompt'] and page.locator('#h3Model').input_value()=='qwen-image' and page.locator('#videoResolution').input_value()=='480P' and not submissions
        page.locator('#generateVideo').click();page.wait_for_timeout(150);assert len(submissions)==1 and submissions[0]['seed']==208 and submissions[0]['references']==[]
        page.locator('#inspirationSearch').fill('');page.locator('#galleryMine').check();page.wait_for_function("document.querySelectorAll('.published-card').length===3");page.locator('.published-thumb').first.click();page.get_by_role('button',name='撤回发布',exact=True).click();page.wait_for_function("document.querySelectorAll('.published-card').length===2");assert client.get('/api/v1/video/jobs/'+third).status_code==200
        page.set_viewport_size({'width':390,'height':844});page.locator('#inspiration').scroll_into_view_if_needed();assert page.evaluate('document.documentElement.scrollWidth<=innerWidth');page.screenshot(path=str(out/'gallery-mobile.png'),full_page=True)
        # History entry and dark primary typography on related pages.
        page.goto('http://fugue.test/video-history.html?kind=image',wait_until='networkidle');page.locator('.history-card').filter(has_text='已完成').first.locator('button').click();page.get_by_role('button',name='发布到灵感广场',exact=True).wait_for();assert page.locator('.history-heading h1').evaluate('(e)=>getComputedStyle(e).color')=='rgb(17, 17, 17)'
        page.screenshot(path=str(out/'history-dark-text.png'));page.goto('http://fugue.test/',wait_until='networkidle');page.locator('#workspace').wait_for(state='visible');assert page.locator('#empty h2').evaluate('(e)=>getComputedStyle(e).color')=='rgb(17, 17, 17)';page.screenshot(path=str(out/'music-dark-text.png'))
        assert not errors,errors
        (out/'result.json').write_text(json.dumps({'passed':True,'isolated_fixture':True,'checks':['empty feed has no preset styles','explicit publish','actual media previews','image video filtering','prompt search','recipe detail','reuse no auto generation','original seed used on next manual generation','mine and withdraw','history publish entry','dark music and video text','mobile bounds'],'errors':errors},ensure_ascii=False,indent=2),encoding='utf-8');browser.close()
print('GALLERY_UI_PASS')
