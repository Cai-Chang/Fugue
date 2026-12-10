"""Isolated real queue and browser UI; real FFmpeg codec acceptance is a separate script."""
import asyncio,json,os,sys,tempfile
from pathlib import Path
from urllib.parse import urlsplit
root=Path(__file__).resolve().parents[1];out=root/'runtime/concat-ui';out.mkdir(exist_ok=True)
os.environ['MUSIC_DATA']=tempfile.mkdtemp(prefix='data-',dir=out);os.environ['MUSIC_ADMIN_PASSWORD']='concat-fixture-password'
sys.path[:0]=[str(root),str(root/'tests'),str(root.parent/'.tools'),str(root.parent/'.tools-web-check')]
from fastapi.testclient import TestClient
from app.main import app,db,ROOT
from app import video_backend,canvas_concat
from test_gallery import completed
from playwright.sync_api import sync_playwright
async def idle(*args):await asyncio.sleep(3600)
video_backend.worker=idle;canvas_concat.binaries=lambda:('fixture-ffmpeg','fixture-ffprobe')
with TestClient(app) as client:
    client.headers.update({'X-Music-Client':'web'});client.post('/api/v1/register',json={'username':'concat_browser','password':'concat-fixture-password'}).raise_for_status()
    first,_=completed(client,'video',prompt='第一镜 · 清晨校园');second,_=completed(client,'video',prompt='第二镜 · 纸飞机')
    cid=client.post('/api/v1/studio/canvases',json={'title':'完整片段拼接验收'}).json()['id'];doc={'nodes':[{'id':'a','kind':'video','resource':'generated:'+first,'x':0,'y':0,'width':320,'height':250},{'id':'b','kind':'video','resource':'generated:'+second,'x':0,'y':330,'width':320,'height':250}]}
    client.put('/api/v1/studio/canvases/'+cid,json={'title':'完整片段拼接验收','version':0,'document':doc}).raise_for_status();errors=[]
    def handler(route):
        url=urlsplit(route.request.url);headers={k:v for k,v in route.request.headers.items() if k in ['content-type','x-music-client']};r=client.request(route.request.method,url.path+('?' +url.query if url.query else ''),content=route.request.post_data_buffer,headers=headers)
        route.fulfill(status=r.status_code,body=r.content,headers={k:v for k,v in r.headers.items() if k.lower() not in ['content-length','transfer-encoding','content-encoding','set-cookie']})
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',headless=True)
        page=browser.new_page(viewport={'width':1750,'height':1150});page.route('**/*',handler);page.on('pageerror',lambda e:errors.append(str(e)));page.goto('http://fugue.test/canvas.html?id='+cid,wait_until='networkidle')
        page.locator('[data-add-node="video_concat"]').click();page.locator('#closeWorkflowPanel').click();page.locator('#fitCanvas').click();card=page.locator('[data-kind=video_concat]');card.get_by_role('button',name='添加画布已完成视频',exact=True).click();page.locator('#fitCanvas').click()
        assert card.locator('.concat-input-row').count()==2 and page.locator('.workflow-edge').count()==2
        assert card.locator('.concat-input-row').first.text_content().find('第一镜')>=0
        card.get_by_role('button',name='下移片段 1',exact=True).click();assert card.locator('.concat-input-row').first.text_content().find('第二镜')>=0
        card.get_by_label('成片名称',exact=True).fill('校园 · 完整片段');card.get_by_label('帧率',exact=True).select_option('25');card.get_by_label('声音',exact=True).select_option('mute')
        page.locator('#saveCanvas').click();page.wait_for_function("document.querySelector('#canvasSaveStatus').textContent==='已保存到云端'")
        page.screenshot(path=str(out/'concat-node-desktop.png'),full_page=True)
        card.get_by_role('button',name='拼接成片',exact=True).click();page.wait_for_function("document.querySelector('.concat-status')?.textContent.includes('等待视频拼接')")
        with db() as con:
            run=con.execute('SELECT * FROM canvas_concat_runs').fetchone();job=con.execute('SELECT * FROM video_jobs WHERE id=?',(run['job_id'],)).fetchone();value=json.loads(job['input']);assert value['concat_clips'][0]['key']=='generated:'+second and value['concat_settings']['fps']==25 and value['concat_settings']['audio']=='mute'
            folder=ROOT/'video/jobs'/job['id'];folder.mkdir(parents=True);output=folder/'video.mp4';output.write_bytes(b'concat-browser-result');con.execute("UPDATE video_jobs SET state='succeeded',stage='拼接完成',progress=100,output=? WHERE id=?",(str(output),job['id']))
        card.locator('.concat-player').wait_for();assert card.get_by_role('link',name='下载完整片段',exact=True).count()==1
        page.locator('#saveCanvas').click();page.wait_for_function("document.querySelector('#canvasSaveStatus').textContent==='已保存到云端'")
        assert client.get('/api/v1/asset-center?kind=video').json()['total']==3
        page.reload(wait_until='networkidle');card.locator('.concat-player').wait_for();assert card.locator('.concat-input-row').first.text_content().find('第二镜')>=0
        for width in [390,320]:
            page.set_viewport_size({'width':width,'height':844});page.locator('#fitCanvas').click();assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        assert not errors,errors
        (out/'result.json').write_text(json.dumps({'passed':True,'checks':['add concat node','link two video nodes','order edit','settings snapshot','queue submit','result and download','asset center','reload order and result','mobile view'],'inference':'fixture queue; separate real FFmpeg acceptance','errors':errors},ensure_ascii=False,indent=2),encoding='utf-8');browser.close()
print('CANVAS_CONCAT_UI_PASS')
