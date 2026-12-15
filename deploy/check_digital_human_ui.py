"""Browser acceptance of authenticated avatar entry and pending model state."""
import os,sys,tempfile,asyncio,json
from pathlib import Path
from urllib.parse import urlsplit
root=Path(__file__).resolve().parents[1];out=root/'runtime/digital-human-ui';out.mkdir(exist_ok=True)
os.environ['MUSIC_DATA']=tempfile.mkdtemp(dir=out);os.environ['MUSIC_ADMIN_PASSWORD']='avatar-fixture-password'
sys.path[:0]=[str(root),str(root.parent/'.tools'),str(root.parent/'.tools-web-check')]
from app.main import app
from app import video_backend
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
async def idle(*args):await asyncio.sleep(3600)
video_backend.worker=idle
with TestClient(app) as client:
 client.headers['X-Music-Client']='web';client.post('/api/v1/register',json={'username':'avatar_demo','password':'avatar-fixture-password'}).raise_for_status()
 def route(r):
  u=urlsplit(r.request.url);h={k:v for k,v in r.request.headers.items() if k in ['content-type','x-music-client']}
  response=client.request(r.request.method,u.path+('?' +u.query if u.query else ''),content=r.request.post_data_buffer,headers=h)
  r.fulfill(status=response.status_code,body=response.content,headers={k:v for k,v in response.headers.items() if k not in ['content-length','content-encoding','transfer-encoding','set-cookie']})
 with sync_playwright() as p:
  browser=p.chromium.launch(executable_path=r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',headless=True);page=browser.new_page(viewport={'width':1440,'height':1050});page.route('**/*',route);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
  page.goto('http://fugue.test/digital-human.html');page.wait_for_function("document.querySelector('#avatarService').textContent.includes('SenseNova')")
  assert page.locator('#avatarSubmit').is_disabled();assert page.locator('a[href="/digital-human.html"]').get_attribute('aria-current')=='page'
  assert page.locator('#avatarRatio').input_value()=='auto'
  for ratio in ['9:16','1:1','4:3','3:4','16:9']:
   page.locator('#avatarRatio').select_option(ratio)
   assert page.locator('#avatarRatio').input_value()==ratio
  page.locator('#avatarMode').select_option('refa2av');assert page.locator('#avatarSpeech').is_visible()
  page.locator('#avatarMode').select_option('refa2v');assert not page.locator('#avatarSpeech').is_visible()
  for mode in ['tts','ref2va']:
   page.locator('#avatarMode').select_option(mode);assert not page.locator('#avatarAudio').is_visible() and not page.locator('#avatarAudio').get_attribute('required');assert page.locator('#avatarSpeech').is_visible()
   assert page.locator('#avatarAudio').is_disabled();assert page.locator('#avatarSubmit').is_disabled()
   if mode=='tts':assert page.locator('#avatarVoice').is_visible() and page.locator('#avatarDuration').is_disabled()
   else:assert page.locator('#avatarVoiceDescription').is_visible() and not page.locator('#avatarDuration').is_disabled()
  page.screenshot(path=str(out/'desktop.png'),full_page=True)
  page.set_viewport_size({'width':390,'height':844});assert page.evaluate('document.documentElement.scrollWidth<=innerWidth');page.screenshot(path=str(out/'mobile.png'),full_page=True)
  assert not errors,errors;browser.close()
print('DIGITAL_HUMAN_UI_PASS')
