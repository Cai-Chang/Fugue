"""Prototype the upstream editor host before changing the live UI."""
import asyncio,json,os,sys,tempfile
from pathlib import Path
from urllib.parse import urlsplit
root=Path(__file__).resolve().parents[1];out=root/'runtime/director-native-probe';out.mkdir(exist_ok=True)
os.environ['MUSIC_DATA']=tempfile.mkdtemp(dir=out);os.environ['MUSIC_ADMIN_PASSWORD']='probe-fixture-password'
sys.path[:0]=[str(root),str(root.parent/'.tools'),str(root.parent/'.tools-web-check')]
from app.main import app
from app import video_backend
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
async def idle(*args):await asyncio.sleep(3600)
video_backend.worker=idle
schemas=json.loads((root/'runtime/director-ui-prototype-schemas.json').read_text())
with TestClient(app) as client:
 client.headers['X-Music-Client']='web';client.post('/api/v1/register',json={'username':'probe_native','password':'probe-fixture-password'}).raise_for_status()
 cid=client.post('/api/v1/studio/canvases',json={'title':'Native Director'}).json()['id']
 client.put('/api/v1/studio/canvases/'+cid,json={'version':0,'title':'Native Director','document':{'nodes':[{'id':'director','kind':'director','x':0,'y':0,'width':1200,'height':1000}],'edges':[]}}).raise_for_status()
 def route(r):
  u=urlsplit(r.request.url);response=client.request(r.request.method,u.path+('?' +u.query if u.query else ''),content=r.request.post_data_buffer,headers={k:v for k,v in r.request.headers.items() if k in ['content-type','x-music-client']})
  r.fulfill(status=response.status_code,body=response.content,headers={k:v for k,v in response.headers.items() if k not in ['content-length','content-encoding','transfer-encoding','set-cookie']})
 with sync_playwright() as p:
  browser=p.chromium.launch(executable_path=r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',headless=True)
  page=browser.new_page(viewport={'width':1600,'height':1200});page.route('**/*',route);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
  page.goto('http://fugue.test/canvas.html?id='+cid);page.locator('[data-node-id=director]').wait_for();page.wait_for_load_state('networkidle')
  result=page.evaluate('''async ({cid,schema})=>{
   const scope='/api/v1/studio/canvases/'+cid+'/director-native/director';window.FugueDirectorHosts=new Map();
   const widgets=[];for(const [k,v] of Object.entries({...schema.input.required,...schema.input.optional})){const m=v[1]||{};if(m.default!==undefined||Array.isArray(v[0]))widgets.push({name:k,type:Array.isArray(v[0])?'combo':v[0],value:m.default??v[0][0],options:m,callback(){},computeSize(){return [1200,20]}})}
   const host=document.createElement('div');host.className='mmx-host';host.style.cssText='height:900px;width:1200px;overflow:auto;background:#222';document.querySelector('[data-node-id=director]').replaceChildren(host);
   const graph={_nodes:[],links:{},getNodeById(id){return this._nodes.find(n=>n.id==id)},setDirtyCanvas(){}};
   const n={id:1,type:'MiniMaxH3Director',comfyClass:'MiniMaxH3Director',widgets,inputs:[],outputs:[],properties:{},size:[1200,1000],pos:[0,0],graph,setDirtyCanvas(){},setSize(s){this.size=s},computeSize(){return this.size},getInputNode(){return null}};graph._nodes=[n];window.FugueDirectorHosts.set(scope,{graph});
   const module=await import(scope+'/ui/minimax_timeline.js');const editor=new module.MiniMaxH3DirectorEditor(n,host,{element:host,options:{}});n._minimaxEditor=editor;window.nativeEditor=editor;
   return {text:host.textContent.slice(0,500),widgets:widgets.length};
  }''',{'cid':cid,'schema':schemas['MiniMaxH3Director']})
  page.wait_for_timeout(1000);page.screenshot(path=str(out/'native.png'),full_page=True);print(result);print('ERRORS',errors);browser.close()
