import copy,json,secrets
import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from app.studio_workspace import CanvasDocument
from app.canvas_workflow import compile_image
from app.main import db
from app import image_backend
from test_studio_workspace import client,upload

def document():
    return {'nodes':[{'id':'story','kind':'note','text':'校园操场上的纸飞机'}, {'id':'style','kind':'style','text':'水彩，暖色日落'}, {'id':'render','kind':'image_generator','settings':{'model':'qwen-image','resolution':'480P'}}], 'edges':[{'id':'a','source':'story','target':'render'},{'id':'b','source':'style','target':'render'}]}

@pytest.mark.parametrize('edge',[{'id':'c','source':'absent','target':'render'}, {'id':'c','source':'render','target':'story'}, {'id':'c','source':'render','target':'render'}, {'id':'a','source':'style','target':'render'}])
def test_invalid_graph(edge):
    doc=document();doc['edges'].append(edge)
    with pytest.raises(ValidationError):CanvasDocument.model_validate(doc)

def test_cycle_and_input_compilation():
    doc=document();doc['nodes'].append({'id':'second','kind':'image_generator'})
    doc['edges'] += [{'id':'c','source':'render','target':'second'},{'id':'d','source':'second','target':'render'}]
    with pytest.raises(ValidationError):CanvasDocument.model_validate(doc)
    doc=document();compiled=compile_image(doc,'render')
    assert compiled['prompt']=='校园操场上的纸飞机\n画风：水彩，暖色日落'
    doc['nodes'][0]['text']='新的内容';assert compile_image(doc,'render')['fingerprint']!=compiled['fingerprint']
    doc['nodes'][0]['text']=''
    with pytest.raises(HTTPException):compile_image(doc,'render')

def test_inserted_text_and_style_nodes_preserve_upstream_context():
    doc=document();original=compile_image(doc,'render')
    doc['nodes'].append({'id':'middle','kind':'note','text':''})
    doc['edges'][0:1]=[{'id':'before','source':'story','target':'middle'},{'id':'after','source':'middle','target':'render'}]
    CanvasDocument.model_validate(doc)
    assert compile_image(doc,'render')==original
    doc['nodes'][-1]['text']='追加：低角度构图'
    assert compile_image(doc,'render')['prompt']=='校园操场上的纸飞机\n追加：低角度构图\n画风：水彩，暖色日落'
    doc['nodes'].append({'id':'middle-style','kind':'style','text':'纸张肌理'})
    doc['edges'] += [{'id':'chain','source':'middle','target':'middle-style'},{'id':'merge','source':'middle-style','target':'render'}]
    result=compile_image(doc,'render')['prompt'];assert result.count('校园操场上的纸飞机')==1 and result.count('追加：低角度构图')==1 and '画风：纸张肌理' in result

def test_image_generation_is_a_context_boundary_and_references_pass_through():
    doc=document();doc['nodes'] += [{'id':'image','kind':'image','resource':'upload:'+'a'*32},{'id':'middle','kind':'note','text':'变成夜景'}]
    doc['edges']=[{'id':'a','source':'image','target':'middle'},{'id':'b','source':'middle','target':'render'}]
    CanvasDocument.model_validate(doc);result=compile_image(doc,'render');assert result['resources']==['upload:'+'a'*32] and '变成夜景' in result['prompt']
    doc['nodes'][3]={'id':'image','kind':'image_generator','text':'不要传播这段上游配方','resource':'generated:'+'a'*32}
    result=compile_image(doc,'render');assert result['resources']==['generated:'+'a'*32] and '不要传播' not in result['prompt']
    doc['nodes'][3]['resource']=None
    with pytest.raises(HTTPException,match='上游图片尚未生成'):compile_image(doc,'render')

def test_unsupported_media_and_indirect_cycles_rejected():
    doc=document();doc['nodes'].append({'id':'audio','kind':'audio','resource':'music:'+'a'*32});doc['edges'].append({'id':'bad','source':'audio','target':'story'})
    with pytest.raises(ValidationError):CanvasDocument.model_validate(doc)
    doc=document();doc['edges'].append({'id':'cycle','source':'render','target':'story'})
    with pytest.raises(ValidationError):CanvasDocument.model_validate(doc)
    with pytest.raises(HTTPException,match='循环'):compile_image(doc,'render')

def test_queue_snapshot_idempotency_references_stale_and_ownership(client,monkeypatch):
    monkeypatch.setattr(image_backend,'configured',lambda:True)
    image=upload(client);doc=document();doc['nodes'].append({'id':'ref','kind':'image','resource':image['key']});doc['edges'].append({'id':'c','source':'ref','target':'render'})
    cid=client.post('/api/v1/studio/canvases',json={'title':'工作流验收'}).json()['id'];url='/api/v1/studio/canvases/'+cid
    assert client.put(url,json={'title':'工作流验收','version':0,'document':doc}).status_code==200
    body={'version':0,'node_id':'render','request_id':secrets.token_hex(16)}
    assert client.post(url+'/image-runs',json=body).status_code==409
    body['version']=1;response=client.post(url+'/image-runs',json=body);assert response.status_code==202,response.text
    run=response.json();assert run['state']=='queued' and not run['stale']
    assert client.post(url+'/image-runs',json=body).json()['id']==run['id']
    assert client.post(url+'/image-runs',json={**body,'request_id':secrets.token_hex(16)}).status_code==409
    with db() as con:
        job=con.execute('SELECT * FROM video_jobs WHERE id=?',(run['job_id'],)).fetchone();value=json.loads(job['input'])
        assert value['kind']=='image' and len(value['reference_paths'])==1 and '@图1' in value['prompt']
        assert value['canvas_workflow']['canvas_id']==cid and value['width']>0
        con.execute("UPDATE video_jobs SET state='failed',error='测试失败提示' WHERE id=?",(run['job_id'],))
    doc['nodes'][0]['text']='新的内容';assert client.put(url,json={'title':'工作流验收','version':1,'document':doc}).status_code==200
    status=client.get(url+'/image-runs/'+run['id']).json();assert status['stale'] and status['error']=='测试失败提示'
    assert 'reference_paths' not in json.dumps(status)
    client.post('/api/v1/logout');client.post('/api/v1/register',json={'username':'other_'+secrets.token_hex(4),'password':'studio-test-password'})
    assert client.get(url+'/image-runs').status_code==404
    assert client.post(url+'/image-runs',json=body).status_code==404
