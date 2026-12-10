"""Real isolated canvas APIs; deterministic model fixture, no paid calls or media inference."""
import asyncio,copy,json,os,sys,tempfile
from pathlib import Path
from urllib.parse import urlsplit
root=Path(__file__).resolve().parents[1];out=root/'runtime/storyboard-ui';out.mkdir(exist_ok=True)
os.environ['MUSIC_DATA']=tempfile.mkdtemp(prefix='data-',dir=out);os.environ['MUSIC_ADMIN_PASSWORD']='storyboard-fixture-password'
sys.path[:0]=[str(root),str(root/'tests'),str(root.parent/'.tools'),str(root.parent/'.tools-web-check')]
from fastapi.testclient import TestClient
from app.main import app
from app import video_backend,lyrics_agent
from test_studio_workspace import upload
from playwright.sync_api import sync_playwright
async def idle(*args):await asyncio.sleep(3600)
video_backend.worker=idle
calls=[]
async def fake(config,messages):
    calls.append(messages)
    return {'shots':[{'id':'shotA','duration':5,'prompt':'清晨，校园门口的中景，年轻女孩背着书包抬头望向阳光。','dialogue':'今天，故事从这里开始。','assets':[]},{'id':'shotB','duration':8,'prompt':'近景，阳光穿过窗边，女孩将纸飞机轻轻推出窗外，镜头缓缓跟随。','dialogue':'把愿望交给风。','assets':[]}]},{'model':'fixture-model-no-real-call'}
lyrics_agent.provider.complete=fake
with TestClient(app) as client:
    client.headers.update({'X-Music-Client':'web'});client.post('/api/v1/register',json={'username':'storyboard_demo','password':'storyboard-fixture-password'}).raise_for_status();asset=upload(client)
    cid=client.post('/api/v1/studio/canvases',json={'title':'校园的第一束光'}).json()['id']
    errors=[]
    def handler(route):
        url=urlsplit(route.request.url);headers={k:v for k,v in route.request.headers.items() if k in ['content-type','x-music-client']}
        response=client.request(route.request.method,url.path+('?' +url.query if url.query else ''),content=route.request.post_data_buffer,headers=headers)
        route.fulfill(status=response.status_code,body=response.content,headers={k:v for k,v in response.headers.items() if k.lower() not in ['content-length','transfer-encoding','content-encoding','set-cookie']})
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',headless=True)
        page=browser.new_page(viewport={'width':1750,'height':1100});page.route('**/*',handler);page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto('http://fugue.test/canvas.html?id='+cid,wait_until='networkidle');page.locator('[data-add-node="storyboard"]').click();page.locator('#closeWorkflowPanel').click();page.locator('#fitCanvas').click()
        board=page.locator('[data-kind="storyboard"]');assert board.count()==1
        def aligned():
            page.wait_for_function("""()=>{const b=document.querySelector('[data-kind="storyboard"]'),p=b?.querySelector('.storyboard-global-input')?.getBoundingClientRect(),t=b?.querySelector('.storyboard-instructions')?.getBoundingClientRect();return p&&t&&Math.abs(p.top+p.height/2-t.top-t.height/2)<2}""")
        aligned()
        board.get_by_role('button',name='＋ 添加镜头',exact=True).click();board.locator('tbody textarea').nth(0).fill('手写的开场画面');board.locator('tbody textarea').nth(1).fill('手写台词')
        aligned()
        board.locator('.storyboard-instructions').fill('温暖的校园故事，女孩把愿望写在纸飞机上，用两个连续镜头表现。')
        board.get_by_role('button',name='＋ 添加镜头',exact=True).click();assert board.locator('tbody tr').count()==2
        board.get_by_role('button',name='删除镜头 2',exact=True).click();assert board.locator('tbody tr').count()==1
        page.keyboard.press('Control+z');assert board.locator('tbody tr').count()==2
        board.get_by_role('button',name='删除镜头 2',exact=True).click()
        board.get_by_role('button',name='＋ 关联素材').click();page.get_by_role('button',name='放入画境',exact=True).click();assert board.locator('.storyboard-assets').text_content().find('scene.png')>=0
        page.locator('#saveCanvas').click();page.wait_for_function("document.querySelector('#canvasSaveStatus').textContent==='已保存到云端'")
        data=client.get('/api/v1/studio/canvases/'+cid).json();assert data['document']['nodes'][0]['shots'][0]['assets'][0]['key']==asset['key']
        board.get_by_role('button',name='AI 生成分镜预览').click();page.get_by_role('button',name='确认填入分镜').wait_for();assert board.locator('tbody tr').count()==1
        page.get_by_role('button',name='确认填入分镜').click();assert board.locator('tbody tr').count()==2 and calls
        assert '2 镜 · 13 秒' in board.locator('.storyboard-count').text_content()
        board.get_by_role('radio',name='选用镜头 2').check();page.locator('#saveCanvas').click();page.wait_for_function("document.querySelector('#canvasSaveStatus').textContent==='已保存到云端'")
        page.screenshot(path=str(out/'storyboard-desktop.png'),full_page=True)
        page.reload(wait_until='networkidle');assert board.locator('tbody tr').count()==2 and board.get_by_role('radio',name='选用镜头 2').is_checked()
        assert board.locator('tbody textarea').first.input_value().startswith('清晨')
        board.get_by_role('button',name='模型设置',exact=True).click();page.get_by_role('heading',name='分镜模型设置').wait_for();assert page.locator('.storyboard-dialog input[type=password]').input_value()=='';page.locator('.storyboard-dialog header button').click()
        saved=client.get('/api/v1/studio/canvases/'+cid).json();doc=saved['document'];board_data=doc['nodes'][0];board_data.update(x=420,y=40)
        shot1,shot2=[s['id'] for s in board_data['shots']]
        doc['nodes'].extend([{'id':'row_text','kind':'note','x':30,'y':50,'width':260,'height':220,'text':'第一镜头参考：明亮的暖色光'},
            {'id':'row_image','kind':'image','x':30,'y':400,'width':260,'height':200,'resource':asset['key']}])
        response=client.put('/api/v1/studio/canvases/'+cid,json={'title':saved['title'],'version':saved['version'],'document':doc});assert response.status_code==200,response.text
        page.reload(wait_until='networkidle');page.locator('#closeWorkflowPanel').click();page.locator('#fitCanvas').click()
        page.mouse.move(1700,1000)
        assert board.locator('.storyboard-shot-port').first.evaluate('(e)=>getComputedStyle(e).opacity')=='0'
        page.locator('[data-node-id="row_text"] .workflow-port.output').click(force=True)
        board.locator('.storyboard-shot-port').nth(0).click(force=True)
        board.locator('.storyboard-table-wrap').evaluate('(e)=>e.scrollTop=e.scrollHeight')
        board.locator('.storyboard-shot-port').nth(1).wait_for(state='visible')
        source=page.locator('[data-node-id="row_image"] .workflow-port.output').bounding_box();target=board.locator('.storyboard-shot-port').nth(1).bounding_box()
        page.mouse.move(source['x']+source['width']/2,source['y']+source['height']/2);page.mouse.down();page.mouse.move(target['x']+target['width']/2,target['y']+target['height']/2,steps=12)
        page.wait_for_function("getComputedStyle(document.querySelectorAll('.storyboard-shot-port')[1]).opacity==='1'")
        page.mouse.up();page.mouse.move(1700,1000)
        page.wait_for_function("getComputedStyle(document.querySelectorAll('.storyboard-shot-port')[1]).opacity==='0'")
        page.locator('[data-node-id="row_text"] .workflow-port.output').click(force=True);board.locator('.storyboard-global-input').click(force=True);aligned()
        page.locator('#saveCanvas').click();page.wait_for_function("document.querySelector('#canvasSaveStatus').textContent==='已保存到云端'")
        edges=client.get('/api/v1/studio/canvases/'+cid).json()['document']['edges'];assert {(e['source'],e.get('target_shot_id')) for e in edges}=={('row_text',shot1),('row_image',shot2),('row_text',None)},edges
        global_edge=next(e for e in edges if not e.get('target_shot_id'))
        endpoint=page.locator('[data-edge-id="'+global_edge['id']+'"]').evaluate('(e)=>{const p=e.getPointAtLength(e.getTotalLength());return new DOMPoint(p.x,p.y).matrixTransform(e.getScreenCTM()).y}')
        port=board.locator('.storyboard-global-input').bounding_box();assert abs(endpoint-port['y']-port['height']/2)<2
        for p in board.locator('.storyboard-shot-port').all():
            if not p.is_visible():continue
            box=p.bounding_box();assert abs(box['y']+box['height']/2-port['y']-port['height']/2)>30
        board.get_by_role('button',name='放大',exact=True).click();page.locator('#fitCanvas').click();aligned();board.get_by_role('button',name='放大',exact=True).click();page.locator('#fitCanvas').click();aligned()
        board.get_by_role('button',name='下移镜头 1').click();page.locator('#saveCanvas').click();page.wait_for_function("document.querySelector('#canvasSaveStatus').textContent==='已保存到云端'")
        changed=client.get('/api/v1/studio/canvases/'+cid).json()['document'];assert changed['nodes'][0]['shots'][1]['id']==shot1 and changed['edges'][0]['target_shot_id']==shot1
        page.screenshot(path=str(out/'storyboard-per-shot-references.png'),full_page=True)
        board.get_by_role('button',name='删除镜头 2',exact=True).click();page.locator('#saveCanvas').click();page.wait_for_function("document.querySelector('#canvasSaveStatus').textContent==='已保存到云端'")
        assert len(client.get('/api/v1/studio/canvases/'+cid).json()['document']['edges'])==2
        page.keyboard.press('Control+z');page.locator('#saveCanvas').click();page.wait_for_function("document.querySelector('#canvasSaveStatus').textContent==='已保存到云端'");assert len(client.get('/api/v1/studio/canvases/'+cid).json()['document']['edges'])==3
        for _ in range(28):board.get_by_role('button',name='＋ 添加镜头',exact=True).click()
        assert board.locator('tbody tr').count()==30 and '30 镜' in board.locator('.storyboard-count').text_content()
        last=board.locator('tbody tr').last.bounding_box();wrap=board.locator('.storyboard-table-wrap').bounding_box();assert last['y']>=wrap['y'] and last['y']+last['height']<=wrap['y']+wrap['height']+2
        board.locator('tbody textarea').nth(58).fill('第30镜，连续添加后可直接编辑。')
        page.locator('#saveCanvas').click();page.wait_for_function("document.querySelector('#canvasSaveStatus').textContent==='已保存到云端'")
        assert len(client.get('/api/v1/studio/canvases/'+cid).json()['document']['nodes'][0]['shots'])==30
        page.screenshot(path=str(out/'storyboard-continuous-add.png'),full_page=True)
        page.reload(wait_until='networkidle');assert board.locator('tbody tr').count()==30
        page.locator('#closeWorkflowPanel').click();page.locator('#fitCanvas').click()
        page.locator('#saveCanvas').click();page.wait_for_function("document.querySelector('#canvasSaveStatus').textContent==='已保存到云端'")
        saved=client.get('/api/v1/studio/canvases/'+cid).json();doc=saved['document'];doc['nodes'].append({'id':'overlap_image','kind':'image','x':100,'y':120,'width':260,'height':200,'resource':asset['key']})
        for n in doc['nodes']:n.pop('asset',None)
        response=client.put('/api/v1/studio/canvases/'+cid,json={'title':saved['title'],'version':saved['version'],'document':doc});assert response.status_code==200,response.text
        page.reload(wait_until='networkidle');page.locator('#closeWorkflowPanel').click();page.locator('#fitCanvas').click()
        lower=page.locator('[data-node-id="row_text"]');upper=page.locator('[data-node-id="overlap_image"]');lower.locator('.canvas-node-header').click();header=upper.locator('.canvas-node-header').bounding_box();page.mouse.click(header['x']+header['width']-45,header['y']+10)
        assert upper.evaluate('(e)=>getComputedStyle(e).isolation')=='isolate' and upper.evaluate('(e)=>getComputedStyle(e).zIndex')=='2'
        box=upper.bounding_box()
        scale=upper.evaluate('(e)=>e.getBoundingClientRect().width/e.offsetWidth')
        for dx,dy in [(20,20),(20,100),(100,170)]:
            assert page.evaluate('([x,y])=>document.elementFromPoint(x,y)?.closest(".canvas-node")?.dataset.nodeId',[box['x']+dx*scale,box['y']+dy*scale])=='overlap_image'
        for width in [390,320]:
            page.set_viewport_size({'width':width,'height':844});page.locator('#fitCanvas').click();assert page.evaluate('document.documentElement.scrollWidth<=innerWidth');aligned()
        assert not errors,errors
        (out/'result.json').write_text(json.dumps({'passed':True,'model_mode':'isolated deterministic fixture','checks':['add storyboard','manual row editing','delete and undo','associated owned asset','AI preview before apply','apply and selected shot','total duration','save and reopen','model settings password empty','mobile canvas viewport'],'errors':errors},ensure_ascii=False,indent=2),encoding='utf-8');browser.close()
print('STORYBOARD_UI_PASS')
