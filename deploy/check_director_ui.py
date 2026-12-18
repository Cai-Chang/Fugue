"""Isolated browser/API acceptance. Model execution is idle; outputs are fixtures."""
import asyncio,json,os,sys,tempfile
from pathlib import Path
from urllib.parse import urlsplit
root=Path(__file__).resolve().parents[1];out=root/'runtime/director-ui';out.mkdir(exist_ok=True)
os.environ['MUSIC_DATA']=tempfile.mkdtemp(dir=out);os.environ['MUSIC_ADMIN_PASSWORD']='director-fixture-password'
sys.path[:0]=[str(root),str(root/'tests'),str(root.parent/'.tools'),str(root.parent/'.tools-web-check')]
from app.main import app,db,ROOT
from app import video_backend,canvas_director
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
from test_canvas_director import document
async def idle(*args):await asyncio.sleep(3600)
video_backend.worker=idle;video_backend.configured=lambda:True;canvas_director.ready=lambda:True
with TestClient(app) as client:
 client.headers['X-Music-Client']='web';client.post('/api/v1/register',json={'username':'director_demo','password':'director-fixture-password'}).raise_for_status()
 cid=client.post('/api/v1/studio/canvases',json={'title':'晨光 · 导演工作台'}).json()['id'];doc=document()
 for n in doc['nodes']:n.update(x=30 if n['id']=='board' else 600,y=60,width=500,height=390)
 client.put('/api/v1/studio/canvases/'+cid,json={'title':'晨光 · 导演工作台','version':0,'document':doc}).raise_for_status()
 errors=[]
 def route(r):
  u=urlsplit(r.request.url);h={k:v for k,v in r.request.headers.items() if k in ['content-type','x-music-client']}
  response=client.request(r.request.method,u.path+('?' +u.query if u.query else ''),content=r.request.post_data_buffer,headers=h)
  r.fulfill(status=response.status_code,body=response.content,headers={k:v for k,v in response.headers.items() if k not in ['content-length','content-encoding','transfer-encoding','set-cookie']})
 with sync_playwright() as p:
  browser=p.chromium.launch(executable_path=r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',headless=True)
  page=browser.new_page(viewport={'width':1536,'height':1050});page.route('**/*',route);page.on('pageerror',lambda e:errors.append(str(e)))
  page.goto('http://fugue.test/canvas.html?id='+cid);page.get_by_role('button',name='打开导演工作台',exact=True).click();panel=page.locator('.director-dialog');assert panel.locator('.director-shot').count()==2
  page.get_by_label('导演公共设定').fill('晨光中的同一间房间，固定角色与服装。')
  page.get_by_label('镜头 1 提示词').fill('镜头一：蓝色杯子上升起蒸汽。')
  panel.get_by_role('button',name='更新输入预览',exact=True).click();panel.locator('.director-preview').get_by_text('导演引擎已就绪',exact=True).wait_for()
  assert '蓝色杯子' in panel.locator('.director-preview pre').first.text_content()
  assert '窗边的书' not in panel.locator('.director-preview pre').first.text_content()
  page.screenshot(path=str(out/'desktop.png'),full_page=True)
  panel.get_by_role('button',name='生成选中镜头',exact=True).click();page.wait_for_function("document.querySelector('.director-dialog .director-main>p:last-of-type')?.textContent.includes('排队')")
  page.reload();page.get_by_role('button',name='打开导演工作台',exact=True).click();assert panel.get_by_role('button',name='生成选中镜头',exact=True).is_disabled()
  with db() as c:
   for r in c.execute('SELECT job_id FROM canvas_director_runs').fetchall():
    path=ROOT/'video/jobs'/r[0]/'video.mp4';path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b'fixture-video')
    c.execute("UPDATE video_jobs SET state='succeeded',stage='生成完成',output=?,progress=100 WHERE id=?",(str(path),r[0]))
  page.wait_for_function("!document.querySelector('.director-dialog .director-primary').disabled")
  panel.get_by_role('button',name='生成选中镜头',exact=True).click();page.wait_for_function("!document.querySelector('.director-dialog .director-primary').disabled")
  panel.get_by_role('button',name='查看候选',exact=True).first.click();page.locator('.director-candidates article').first.wait_for();assert page.locator('.director-candidates article').count()==1; page.locator('.director-candidates').get_by_role('button',name='选用此候选',exact=True).click()
  panel.get_by_role('button',name='送到片段拼接',exact=True).click()
  page.wait_for_function("document.querySelector('#notice')?.textContent.includes('已创建片段拼接')")
  saved=client.get('/api/v1/studio/canvases/'+cid).json();assert any(n['kind']=='video_concat' and len(n['concat_assets'])==2 for n in saved['document']['nodes'])
  page.set_viewport_size({'width':390,'height':844});page.screenshot(path=str(out/'mobile.png'),full_page=True)
  assert panel.evaluate('(e)=>e.scrollWidth<=e.clientWidth+2')
  assert not errors,errors;browser.close()
print('DIRECTOR_UI_PASS: edit, preview, batch, refresh, candidates, concat, mobile')
