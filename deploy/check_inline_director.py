"""Browser acceptance for the inline Director node."""
import asyncio,json,os,sys,tempfile
from pathlib import Path
from urllib.parse import urlsplit
root=Path(__file__).resolve().parents[1];out=root/'runtime/director-native-probe';out.mkdir(parents=True,exist_ok=True)
os.environ['MUSIC_DATA']=tempfile.mkdtemp(dir=out);os.environ['MUSIC_ADMIN_PASSWORD']='probe-fixture-password'
sys.path[:0]=[str(root),str(root.parent/'.tools'),str(root.parent/'.tools-web-check')]
from app.main import app
from app import video_backend
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
async def idle(*args):await asyncio.sleep(3600)
video_backend.worker=idle
with TestClient(app) as client:
 client.headers['X-Music-Client']='web';client.post('/api/v1/register',json={'username':'probe_native','password':'probe-fixture-password'}).raise_for_status()
 cid=client.post('/api/v1/studio/canvases',json={'title':'Native Director'}).json()['id']
 client.put('/api/v1/studio/canvases/'+cid,json={'version':0,'title':'Native Director','document':{'nodes':[{'id':'director','kind':'director','x':0,'y':0,'width':1200,'height':1000,'video_settings':{'ratio':'9:16','resolution':'480P','seed':42}}],'edges':[]}}).raise_for_status()
 failures=[]
 def route(r):
  u=urlsplit(r.request.url);response=client.request(r.request.method,u.path+('?' +u.query if u.query else ''),content=r.request.post_data_buffer,headers={k:v for k,v in r.request.headers.items() if k in ['content-type','x-music-client']})
  if '/director-native/' in u.path and response.status_code>=400:failures.append((u.path,response.status_code))
  r.fulfill(status=response.status_code,body=response.content,headers={k:v for k,v in response.headers.items() if k not in ['content-length','content-encoding','transfer-encoding','set-cookie']})
 with sync_playwright() as p:
  browser=p.chromium.launch(executable_path=r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',headless=True)
  page=browser.new_page(viewport={'width':1600,'height':1200});page.route('**/*',route);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
  page.add_init_script("localStorage.setItem('mmx_director_ui_locale','en')")
  page.goto('http://fugue.test/canvas.html?id='+cid);page.locator('[data-node-id=director]').wait_for();page.wait_for_load_state('networkidle')
  page.locator('.director-inline .bd-wrap').wait_for()
  page.wait_for_timeout(1200)
  page.locator('#closeWorkflowPanel').click()
  assert page.locator('dialog[open]').count()==0
  assert page.locator('[data-add-node=director] svg').count()==1
  assert page.locator('[data-add-node=director] small').inner_text()
  initial=client.get('/api/v1/studio/canvases/'+cid).json()['document']['nodes'][0]['director_state']['widgets']
  print('INITIAL',initial['width'],initial['height'],initial['seed'],json.loads(initial['timeline_data']).get('output'))
  assert (initial['width'],initial['height'],initial['seed'])==(480,864,42)
  assert page.locator('.bd-wrap.locale-zh').count()==1
  assert page.get_by_role('button',name='导入导演包',exact=True).count()==1
  assert page.get_by_role('button',name='导出导演包',exact=True).count()==1
  assert 'Prompt group' not in page.locator('.director-inline').inner_text()
  print('CHINESE_DEFAULT_WITH_LEGACY_EN_PASS')
  print('INLINE_AND_PORTRAIT_MIGRATION_PASS')
  page.locator('.director-native-settings>summary').click()
  page.get_by_label('width',exact=True).first.fill('896')
  page.get_by_label('width',exact=True).first.press('Tab')
  page.get_by_label('frame_rate',exact=True).fill('30')
  page.get_by_label('frame_rate',exact=True).press('Tab')
  page.wait_for_timeout(500)
  page.get_by_role('button',name='保存导演台',exact=True).click()
  page.wait_for_timeout(700)
  saved=client.get('/api/v1/studio/canvases/'+cid).json()
  print('SAVED',saved['document']['nodes'][0].get('director_state',{}).get('widgets',{}).get('width'))
  assert saved['document']['nodes'][0]['director_state']['widgets']['width']==896
  assert saved['document']['nodes'][0]['director_state']['widgets']['frame_rate']==30
  assert json.loads(saved['document']['nodes'][0]['director_state']['widgets']['timeline_data'])['frameRate']==30
  def prompt_layout():
   return page.evaluate("""()=>{const root=document.querySelector('[data-node-id=director] .bd-wrap');root.style.setProperty('height','700px','important');root.style.setProperty('min-height','0','important');root.style.setProperty('max-height','700px','important');return [...root.querySelectorAll('.bd-batch-card')].filter(c=>c.offsetHeight).map(c=>{const p=c.querySelector('.bd-batch-prompts'),l=c.querySelector('.bd-seg-loras-wrap'),e=p?.querySelector('.bd-token-editor,textarea');const rect=x=>{const r=x?.getBoundingClientRect();return r?{top:r.top,bottom:r.bottom,height:r.height}:null};return {prompt:rect(p),lora:rect(l),editor:rect(e)}})}""")
  page.wait_for_timeout(200)
  layout=prompt_layout();page.wait_for_timeout(200);layout=prompt_layout()
  print('PROMPT_LAYOUT',layout)
  assert layout and all(v['prompt']['height']>=140 and v['lora']['top']>=v['prompt']['bottom']-1 and (not v['editor'] or v['editor']['bottom']<=v['prompt']['bottom']+1) for v in layout),layout
  print('PROMPT_LORA_COMPACT_LAYOUT_PASS')
  task=page.locator('[data-node-id=director] [data-r=global-task]')
  assert task.locator('option').count()==7
  values=task.locator('option').evaluate_all('(items)=>items.map(o=>o.value)')
  task.select_option(next(v for v in values if v.startswith('i2v ')))
  task.select_option(next(v for v in values if v.startswith('t2v ')))
  page.get_by_role('button',name='+ 添加分组',exact=True).click()
  page.locator('#zoomCanvasOut').evaluate('(el)=>el.click()')
  page.wait_for_timeout(500)
  before=page.evaluate("""()=>{const e=[...FugueDirectorHosts.values()][0].graph._nodes[0]._minimaxEditor;window.dragEditor=e;const draw=e._drawTimelineCanvas.bind(e);e._drawTimelineCanvas=(...a)=>{window.lastTimelineDrag=e._drag?.kind||null;return draw(...a)};return {ids:e.timeline.segments.map(s=>s.id),frames:e.getTotalFrames()}}""")
  canvas=page.locator('[data-node-id=director] .bd-wrap canvas').first
  canvas.scroll_into_view_if_needed();box=canvas.bounding_box()
  page.mouse.move(box['x']+box['width']*.2,box['y']+box['height']*.7);page.mouse.down()
  page.mouse.move(box['x']+box['width']*.9,box['y']+box['height']*.7,steps=16)
  page.wait_for_timeout(150)
  assert page.evaluate("dragEditor._drag?.kind")=='reorder'
  page.screenshot(path=str(out/'timeline-drag.png'))
  page.mouse.up();page.wait_for_timeout(300)
  after=page.evaluate("({ids:dragEditor.timeline.segments.map(s=>s.id),frames:dragEditor.getTotalFrames(),drag:dragEditor._drag,drawDrag:window.lastTimelineDrag})")
  assert after['ids']==list(reversed(before['ids'])),(before,after)
  assert after['frames']==before['frames'] and after['drag'] is None and after['drawDrag'] is None,after
  print('TASK_OPTIONS_AND_SCALED_TRACK_REORDER_PASS')
  page.get_by_role('button',name='保存导演台',exact=True).click();page.wait_for_timeout(500)
  page.reload();page.locator('.director-inline .bd-wrap').wait_for();page.wait_for_timeout(800)
  page.locator('[data-add-node=director]').evaluate('(el)=>el.click()')
  page.wait_for_function("document.querySelectorAll('.director-inline .bd-wrap').length===2",timeout=12000)
  page.wait_for_timeout(1200)
  assert not failures,failures
  latest=client.get('/api/v1/studio/canvases/'+cid).json()['document']['nodes']
  assert len(latest)==2 and all(n.get('director_state') for n in latest)
  print('NEW_UNSAVED_DIRECTOR_MOUNT_PASS')
  page.reload();page.wait_for_function("document.querySelectorAll('.director-inline .bd-wrap').length===2",timeout=12000)
  result=page.evaluate(r'''()=>[...document.querySelectorAll('.director-inline *')].filter(e=>{const c=getComputedStyle(e).backgroundColor;const m=c.match(/^rgb\((\d+), (\d+), (\d+)\)/);return m&&Math.max(+m[1],+m[2],+m[3])<80}).map(e=>[e.tagName,e.className]).slice(0,30)''')
  page.wait_for_timeout(1000);page.screenshot(path=str(out/'native.png'),full_page=True);print(result);print('ERRORS',errors);assert not errors,errors;browser.close()
