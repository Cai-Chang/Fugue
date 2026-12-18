"""Real isolated APIs and queue; inference is intentionally idle and completion is a fixture."""
import asyncio,json,os,sys,tempfile,time
from pathlib import Path
from urllib.parse import urlsplit
root=Path(__file__).resolve().parents[1];out=root/'runtime/canvas-video-ui';out.mkdir(exist_ok=True)
os.environ['MUSIC_DATA']=tempfile.mkdtemp(prefix='data-',dir=out);os.environ['MUSIC_ADMIN_PASSWORD']='canvas-video-fixture-password'
sys.path[:0]=[str(root),str(root/'tests'),str(root.parent/'.tools'),str(root.parent/'.tools-web-check')]
from fastapi.testclient import TestClient
from app.main import app,db,ROOT
from app import video_backend
from test_studio_workspace import upload
from playwright.sync_api import sync_playwright
async def idle(*args):await asyncio.sleep(3600)
video_backend.worker=idle;video_backend.configured=lambda:True
with TestClient(app) as client:
    client.headers.update({'X-Music-Client':'web'});client.post('/api/v1/register',json={'username':'canvas_video_demo','password':'canvas-video-fixture-password'}).raise_for_status();asset=upload(client)
    cid=client.post('/api/v1/studio/canvases',json={'title':'镜头视频工作流'}).json()['id']
    document={'nodes':[{'id':'board','kind':'storyboard','x':40,'y':30,'width':1000,'height':650,'text':'温暖、自然、连续的校园叙事。','shots':[{'id':'first','duration':6,'prompt':'清晨，女孩在校门口抬头看向阳光，镜头缓慢推进。','dialogue':'今天，新的故事开始了。','assets':[{k:asset[k] for k in ['key','name','kind']}]},{'id':'second','duration':8,'prompt':'女孩将白色纸飞机推向窗外，镜头跟随纸飞机。','dialogue':'把愿望交给风。','assets':[]}],'active_shot_id':'first'}]}
    client.put('/api/v1/studio/canvases/'+cid,json={'title':'镜头视频工作流','version':0,'document':document}).raise_for_status();errors=[]
    submitting_checks=[]
    def route_handler(route):
        if route.request.method=='POST' and urlsplit(route.request.url).path.endswith('/video-runs'):
            text=page.locator('.canvas-video-dialog .canvas-video-state').text_content()
            assert '正在保存并提交本次任务' in text and '生成完成' not in text,text
            assert page.locator('.canvas-video-dialog progress').evaluate('(e)=>e.value')==0
            submitting_checks.append(text)
        url=urlsplit(route.request.url);headers={k:v for k,v in route.request.headers.items() if k in ['content-type','x-music-client']};r=client.request(route.request.method,url.path+('?' +url.query if url.query else ''),content=route.request.post_data_buffer,headers=headers)
        route.fulfill(status=r.status_code,body=r.content,headers={k:v for k,v in r.headers.items() if k.lower() not in ['content-length','transfer-encoding','content-encoding','set-cookie']})
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',headless=True)
        page=browser.new_page(viewport={'width':1800,'height':1150});page.route('**/*',route_handler);page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto('http://fugue.test/canvas.html?id='+cid,wait_until='networkidle');page.locator('#closeWorkflowPanel').click();page.locator('#fitCanvas').click();board=page.locator('[data-kind=storyboard]')
        page.wait_for_function("document.querySelectorAll('.storyboard-shot-output').length===2")
        # Whole-board output belongs alongside the story input, rather than any shot row.
        whole=board.locator('.workflow-port.output:not([data-source-shot])').bounding_box();instructions=board.locator('.storyboard-instructions').bounding_box();assert abs(whole['y']+whole['height']/2-instructions['y']-instructions['height']/2)<2
        board.get_by_role('button',name='创建镜头 1 视频节点',exact=True).click();panel=page.locator('.canvas-video-dialog');panel.wait_for();page.wait_for_function("document.querySelector('.canvas-video-warning')?.textContent.includes('6秒')")
        assert page.locator('[data-kind=video_generator]').count()==1 and panel.get_by_label('视频时长 / 秒',exact=True).input_value()=='6'
        assert panel.locator('.canvas-video-reference-map figure').count()==1 and '@图1' in panel.locator('.canvas-video-reference-map').text_content()
        assert panel.get_by_role('button',name='恢复自动合并',exact=True).count()==0
        assert '此处可直接修改' not in panel.text_content()
        assert 'scene.png' not in panel.locator('.canvas-video-reference-map').text_content()
        with db() as con:assert con.execute('SELECT COUNT(*) FROM video_jobs').fetchone()[0]==0
        page.screenshot(path=str(out/'shot-video-parameters-desktop.png'),full_page=True)
        panel.get_by_label('实际提交描述',exact=True).fill('旧的手动内容 @图9')
        panel.get_by_label('清晰度',exact=True).select_option('480P');panel.get_by_label('画面比例',exact=True).select_option('9:16');panel.get_by_label('随机种子',exact=True).fill('208');panel.get_by_label('视频生成提示词',exact=True).fill('校门口的女孩抬头微笑，镜头缓慢推进。');panel.get_by_role('button',name='更新输入预览',exact=True).click();page.wait_for_function("document.querySelector('.canvas-video-warning')?.textContent.includes('480P')")
        rebuilt=panel.get_by_label('实际提交描述',exact=True).input_value()
        assert '校门口的女孩抬头微笑' in rebuilt and '@图1' in rebuilt and '旧的手动内容' not in rebuilt and '@图9' not in rebuilt
        assert panel.locator('.canvas-video-reference-map figure').count()==1
        final='女孩向 @图1 中的窗户走去，镜头缓慢推进。'
        panel.get_by_label('实际提交描述',exact=True).fill(final)
        panel.get_by_role('button',name='生成视频',exact=True).click();page.wait_for_function("document.querySelector('.canvas-video-dialog .canvas-video-state')?.textContent.includes('等待视频生成')")
        with db() as con:
            r=con.execute('SELECT * FROM video_jobs').fetchone();value=json.loads(r['input']);assert value['duration']==6 and value['resolution']=='480P' and value['ratio']=='9:16' and value['seed']==208
            assert value['prompt']==final and '参考图1' in value['compiled_prompt'] and len(value['reference_paths'])==1
            run=con.execute('SELECT * FROM canvas_video_runs').fetchone();assert run['node_id']
            folder=ROOT/'video/jobs'/r['id'];folder.mkdir(parents=True);file=folder/'video.mp4';file.write_bytes(b'isolated-video-fixture');con.execute("UPDATE video_jobs SET state='succeeded',stage='生成完成',progress=100,output=? WHERE id=?",(str(file),r['id']))
        page.wait_for_function("document.querySelector('.canvas-video-dialog .canvas-video-state')?.textContent.includes('生成完成')")
        panel.locator('header button').click();page.locator('.canvas-video-player').wait_for();assert page.get_by_role('link',name='下载视频',exact=True).count()==1
        page.locator('#saveCanvas').click();page.wait_for_function("document.querySelector('#canvasSaveStatus').textContent==='已保存到云端'")
        saved=client.get('/api/v1/studio/canvases/'+cid).json();edge=saved['document']['edges'][0];assert edge['source_shot_id']=='first'
        assert client.get('/api/v1/asset-center?kind=video').json()['total']==1
        page.reload(wait_until='networkidle');page.locator('.canvas-video-player').wait_for();assert page.locator('[data-kind=video_generator]').count()==1
        page.locator('.canvas-video-config').click();panel.wait_for();page.wait_for_function("document.querySelector('.canvas-video-warning')?.textContent.includes('6秒')")
        for width in [390,320]:
            page.set_viewport_size({'width':width,'height':844});assert panel.evaluate('(e)=>e.getBoundingClientRect().width<=innerWidth');assert panel.get_by_label('视频生成提示词',exact=True).input_value().startswith('校门口');assert panel.get_by_label('实际提交描述',exact=True).input_value()==final
        page.set_viewport_size({'width':1800,'height':1150})
        panel.get_by_label('视频生成提示词',exact=True).fill('同一人物在 @图1 的窗边转身，@图1 中的人微笑。')
        panel.get_by_role('button',name='更新输入预览',exact=True).click()
        page.wait_for_function("document.querySelector('.canvas-video-final-prompt')?.value.includes('窗边转身')")
        panel.get_by_role('button',name='更新输入预览',exact=True).wait_for(state='visible')
        page.wait_for_function("document.querySelector('.canvas-video-warning')?.textContent.includes('服务已连接')")
        final=panel.get_by_label('实际提交描述',exact=True).input_value()
        assert '窗边转身' in final and final.count('@图1')>=2 and '台词/旁白提示' in final
        panel.get_by_role('button',name='生成视频',exact=True).click()
        page.wait_for_function("document.querySelector('.canvas-video-dialog .canvas-video-state')?.textContent.includes('等待视频生成')")
        assert len(submitting_checks)==2
        with db() as con:
            assert con.execute('SELECT COUNT(*) FROM video_jobs').fetchone()[0]==2
            pending=con.execute("SELECT * FROM video_jobs WHERE state='queued'").fetchone()
            assert json.loads(pending['input'])['prompt']==final
            pending_id=pending['id']
        panel.locator('header button').click()
        # Keep an older run ID in the saved document, then trash its old output.
        saved=client.get('/api/v1/studio/canvases/'+cid).json()
        old=client.get('/api/v1/studio/canvases/'+cid+'/video-runs').json()['items'][-1]
        target=next(n for n in saved['document']['nodes'] if n['kind']=='video_generator')
        target['run_id']=old['id'];target_id=target['id']
        for n in saved['document']['nodes']:n.pop('asset',None)
        client.put('/api/v1/studio/canvases/'+cid,json={k:saved[k] for k in ['title','version','document']}).raise_for_status()
        client.delete('/api/v1/asset-center/generated/'+old['job_id']).raise_for_status()
        with db() as con:con.execute("UPDATE video_jobs SET state='running',stage='模型正在处理',progress=52 WHERE id=?",(pending_id,))
        page.reload(wait_until='networkidle')
        page.wait_for_function("[...document.querySelectorAll('.canvas-video-state')].some(e=>e.textContent.includes('模型正在处理'))")
        card=page.locator('[data-node-id="'+target_id+'"]')
        assert card.locator('progress').is_visible() and card.locator('progress').evaluate('(e)=>e.value')==52
        assert '生成完成' not in card.locator('.canvas-video-state').text_content()
        card.locator('.canvas-video-config').click();panel.wait_for()
        assert panel.locator('progress').evaluate('(e)=>e.value')==52
        with db() as con:con.execute("UPDATE video_jobs SET state='canceled',stage='已取消' WHERE id=?",(pending_id,))
        panel.locator('header button').click();page.set_viewport_size({'width':1800,'height':1150});page.locator('#fitCanvas').click();board.locator('.storyboard-table-wrap').evaluate('(e)=>e.scrollTop=e.scrollHeight');board.locator('.storyboard-shot-output').nth(1).wait_for(state='visible');board.locator('.storyboard-shot-output').nth(1).click(force=True)
        panel.wait_for();page.wait_for_function("document.querySelector('.canvas-video-warning')?.textContent.includes('8秒')");assert page.locator('[data-kind=video_generator]').count()==2
        panel.locator('header button').click();assert not errors,errors
        (out/'result.json').write_text(json.dumps({'passed':True,'inference':'isolated fixture; no GPU generation','checks':['per-shot video creation','whole output anchored to instruction right','parameter dialog','reference preview and mapping','opening does not submit','queue submit','parameter snapshot','completion preview/download','asset center output','reload recovery','mobile dialog'],'errors':errors},ensure_ascii=False,indent=2),encoding='utf-8');browser.close()
print('CANVAS_VIDEO_UI_PASS')
