"""Live menu acceptance; does not submit GPU generation."""
import sys,secrets,json
from pathlib import Path
r=Path(__file__).resolve().parents[1];sys.path.insert(0,str(r.parent/'.tools-web-check'))
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
 b=p.chromium.launch(executable_path=r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',headless=True)
 c=b.new_context(viewport={'width':1440,'height':1100});base='http://192.168.210.10:18080'
 res=c.request.post(base+'/api/v1/register',headers={'X-Music-Client':'web'},data={'username':'hdcheck_'+secrets.token_hex(4),'password':secrets.token_urlsafe(24)});assert res.status==201,res.status
 page=c.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.goto(base+'/video.html',wait_until='networkidle')
 page.wait_for_function("document.getElementById('h3Model').options.length>0")
 assert page.locator('#videoResolution').input_value()=='768P'
 page.locator('#ratioTrigger').click()
 for v in ['480P','768P','1080P','2K']:
  o=page.locator('[data-resolution="'+v+'"]');assert o.is_visible() and o.is_enabled();o.click();assert page.locator('#videoResolution').input_value()==v
 assert page.locator('[data-resolution="4K"]').is_hidden()
 page.screenshot(path=str(r/'runtime/open-h3-live-menu.png'))
 assert not errors,errors
 print('LIVE_FOUR_RESOLUTIONS_PASS')
 b.close()
