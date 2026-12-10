import copy,json,secrets
import pytest
from app.main import db
from app import lyrics_agent
from app.canvas_workflow import compile_image
from test_studio_workspace import client,upload

def document():
    shot={'id':'shot1','duration':5,'prompt':'中景，少女在校门抬头望向清晨天空','dialogue':'新的故事开始了','assets':[]}
    return {'nodes':[{'id':'story','kind':'note','text':'绝不能把整个故事混入单镜画面','x':0,'y':0},
        {'id':'style','kind':'style','text':'自然光，温暖电影质感','x':0,'y':300},
        {'id':'board','kind':'storyboard','text':'拆成开场与结尾','x':450,'y':0,'width':1000,'height':600,'shots':[shot],'active_shot_id':'shot1'},
        {'id':'image','kind':'image_generator','x':1600,'y':0,'text':'细节清晰'}],
        'edges':[{'id':'a','source':'story','target':'board'},{'id':'b','source':'style','target':'board'},{'id':'c','source':'board','target':'image'}]}

def canvas(client,doc=None):
    cid=client.post('/api/v1/studio/canvases',json={'title':'分镜测试'}).json()['id']
    value=doc or document();r=client.put('/api/v1/studio/canvases/'+cid,json={'title':'分镜测试','version':0,'document':value});assert r.status_code==200,r.text
    return cid,value

def request(client,cid,**extra):return client.post('/api/v1/studio/canvases/'+cid+'/storyboard-drafts',json={'version':1,'node_id':'board',**extra})

def test_structured_shots_roundtrip_and_single_shot_boundary(client):
    cid,doc=canvas(client);result=client.get('/api/v1/studio/canvases/'+cid).json();board=result['document']['nodes'][2]
    assert board['shots'][0]['dialogue']=='新的故事开始了' and board['height']==600
    compiled=compile_image(result['document'],'image')
    assert '校门' in compiled['prompt'] and '自然光' in compiled['prompt']
    assert '绝不能把整个故事' not in compiled['prompt'] and '新的故事开始了' not in compiled['prompt']
    doc['nodes'][2]['active_shot_id']=None
    from fastapi import HTTPException
    with pytest.raises(HTTPException):compile_image(doc,'image')

@pytest.mark.parametrize('change',[lambda b:b['shots'][0].update(duration=-1),lambda b:b['shots'].append(copy.deepcopy(b['shots'][0])),lambda b:b.update(active_shot_id='missing'),lambda b:b.update(storyboard_duration=.1)])
def test_invalid_shots_rejected_without_overwriting(client,change):
    cid,doc=canvas(client);change(doc['nodes'][2]);assert client.put('/api/v1/studio/canvases/'+cid,json={'title':'分镜测试','version':1,'document':doc}).status_code==422
    assert client.get('/api/v1/studio/canvases/'+cid).json()['version']==1

def test_ai_returns_preview_only_and_uses_upstream_context(client,monkeypatch):
    cid,doc=canvas(client);seen=[]
    async def fake(config,messages):seen.extend(messages);return {'shots':doc['nodes'][2]['shots']},{'model':'test-model'}
    monkeypatch.setattr(lyrics_agent.provider,'complete',fake)
    r=request(client,cid,count=1,duration=8);assert r.status_code==200,r.text
    assert r.json()['preview_only'] and r.json()['shots'][0]['duration']==8
    assert '自然光' in seen[1]['content'] and '整个故事' in seen[1]['content']
    saved=client.get('/api/v1/studio/canvases/'+cid).json();assert saved['version']==1 and saved['document']['nodes'][2]['shots'][0]['duration']==5

def test_ai_missing_key_and_invalid_json_do_not_modify_canvas(client,monkeypatch):
    cid,doc=canvas(client)
    assert request(client,cid).status_code==422
    async def invalid(config,messages):return {'shots':[{'unexpected':'bad'}]},{'model':'test'}
    monkeypatch.setattr(lyrics_agent.provider,'complete',invalid)
    assert request(client,cid).status_code==502
    assert client.get('/api/v1/studio/canvases/'+cid).json()['version']==1

def test_ai_conflicts_and_ownership(client,monkeypatch):
    cid,doc=canvas(client)
    async def fake(config,messages):
        with db() as con:con.execute('UPDATE studio_canvases SET version=version+1 WHERE id=?',(cid,))
        return {'shots':doc['nodes'][2]['shots']},{'model':'test'}
    monkeypatch.setattr(lyrics_agent.provider,'complete',fake)
    assert request(client,cid).status_code==409
    client.post('/api/v1/logout');client.post('/api/v1/register',json={'username':'shot_'+secrets.token_hex(4),'password':'storyboard-test-password'})
    assert request(client,cid).status_code==404

def test_associated_assets_permission_import_and_share(client):
    asset=upload(client);doc=document();doc['nodes'][2]['shots'][0]['assets']=[{k:asset[k] for k in ['key','name','kind']}]
    cid,_=canvas(client,doc);assert compile_image(doc,'image')['resources']==[asset['key']]
    response=client.post('/api/v1/studio/canvases/'+cid+'/share',json={'version':1,'days':1,'include_media':True});assert response.status_code==201,response.text
    value=response.json();sid,token=value['url'].split('#')[1].split('.')
    public=client.get('/api/v1/canvas-shares/'+sid,headers={'X-Canvas-Share':token}).json();assert asset['key'] not in json.dumps(public)
    client.post('/api/v1/logout');client.post('/api/v1/register',json={'username':'import_'+secrets.token_hex(4),'password':'storyboard-test-password'})
    cid2=client.post('/api/v1/studio/canvases',json={'title':'other'}).json()['id']
    assert client.put('/api/v1/studio/canvases/'+cid2,json={'title':'other','version':0,'document':doc}).status_code==404
    imported=client.post('/api/v1/studio/canvas-imports',files={'file':('canvas.json',json.dumps({'title':'import','document':doc}).encode(),'application/json')})
    assert imported.status_code==201 and imported.json()['warnings']
    saved=client.get('/api/v1/studio/canvases/'+imported.json()['id']).json();assert saved['document']['nodes'][2]['shots'][0]['assets']==[]

def test_per_shot_text_and_image_connections_are_isolated(client):
    asset=upload(client);doc=document();board=doc['nodes'][2]
    board['shots'].append({'id':'shot2','duration':6,'prompt':'第二镜头独立画面','dialogue':'','assets':[]})
    doc['nodes'].extend([{'id':'hint1','kind':'note','text':'第一镜专属：红色书包','x':0,'y':600},
        {'id':'hint2','kind':'note','text':'第二镜专属：白色纸飞机','x':0,'y':900},
        {'id':'reference','kind':'image','resource':asset['key'],'x':0,'y':1200}])
    doc['edges'].extend([{'id':'r1','source':'hint1','target':'board','target_shot_id':'shot1'},
        {'id':'r2','source':'hint2','target':'board','target_shot_id':'shot2'},
        {'id':'r3','source':'reference','target':'board','target_shot_id':'shot1'},
        {'id':'r4','source':'hint1','target':'board','target_shot_id':'shot2'}])
    cid,_=canvas(client,doc)
    first=compile_image(doc,'image');assert '红色书包' in first['prompt'] and '白色纸飞机' not in first['prompt'] and first['resources']==[asset['key']]
    board['active_shot_id']='shot2';second=compile_image(doc,'image');assert '白色纸飞机' in second['prompt'] and second['resources']==[]
    assert client.get('/api/v1/studio/canvases/'+cid).json()['document']['edges'][-1]['target_shot_id']=='shot2'

def test_deleted_or_wrong_target_shot_connection_rejected(client):
    doc=document();doc['edges'].append({'id':'bad','source':'story','target':'board','target_shot_id':'missing'})
    cid=client.post('/api/v1/studio/canvases',json={'title':'错误镜头连接'}).json()['id']
    assert client.put('/api/v1/studio/canvases/'+cid,json={'title':'test','version':0,'document':doc}).status_code==422
