import json,uuid
from pathlib import Path
import pytest
from fastapi import HTTPException
from app import director_native as native,director_proxy,canvas_director
from app.main import db
from test_studio_workspace import client
from test_storyboard import canvas

def state():
    w=native.defaults(native.schemas()['MiniMaxH3Director']);w['timeline_data']=json.dumps({'global':{},'segments':[{'id':'a','start':0,'length':124,'prompt':'一个蓝色杯子'}],'output':{'exportMode':'all'}})
    return {'widgets':w,'addons':{}}

def test_native_rejects_foreign_graph_and_unsafe_media():
    s=state();s['widgets']['model']=['malicious',0]
    with pytest.raises(HTTPException):native.validate_state(s)
    s=state();s['widgets']['timeline_data']=json.dumps({'segments':[{'refs':[{'imageFile':'../../etc/passwd'}]}]})
    with pytest.raises(HTTPException):native.validate_state(s)
    assert native.namespace('alice','c','n')!=native.namespace('bob','c','n')
    s=state();s['widgets']['timeline_data']=json.dumps({'output':{'mode':'fixed','width':100000,'height':100000}})
    with pytest.raises(HTTPException):native.validate_state(s)
    s=state();s['widgets']['timeline_data']=json.dumps({'segments':[{'length':10**12}]})
    with pytest.raises(HTTPException):native.validate_state(s)

def test_native_graph_uses_one_director_and_real_addons(tmp_path):
    for name in ('start_end.json','reference.json'):(tmp_path/name).write_text(json.dumps({k:{'class_type':k,'inputs':{}} for k in ('model','clip','video_vae','audio_vae')}))
    s=state();s['addons']={'refine':{'enabled':True,'widgets':native.defaults(native.schemas()['MiniMaxH3DirectorRefine'])}}
    g=native.build_graph(tmp_path,native.schemas(),native.validate_state(s),'fugue/'+'a'*32,'private')
    assert sum(n['class_type']=='MiniMaxH3Director' for n in g.values())==1
    assert g['1']['inputs']['refine']==['refine',0]
    assert g['refine']['inputs']['sigmas']==['refine_sigmas',0]
    assert g['refine_sigmas']['inputs']['denoise']==.35
    assert 'delivery' in g and 'first-pass-save' in g

def test_native_owned_media_queue_and_idempotency(client,monkeypatch,tmp_path):
    monkeypatch.setattr(canvas_director,'ready',lambda:True);monkeypatch.setattr(director_proxy,'config',lambda:{'control_root':str(tmp_path)})
    monkeypatch.setattr(director_proxy,'folders',lambda:tmp_path)
    cid,_=canvas(client,{'nodes':[{'id':'dir','kind':'director','director_state':state()}],'edges':[]})
    route='/api/v1/studio/canvases/'+cid+'/director-native/dir'
    schema=client.get(route+'/schema');assert schema.status_code==200
    assert 'LoadImage' not in schema.json()['schemas']
    token=uuid.uuid4().hex
    payload={'version':1,'request_id':token}
    first=client.post(route+'/run',json=payload);assert first.status_code==202,first.text
    assert client.post(route+'/run',json=payload).json()==first.json()
    assert client.post(route+'/run',json={'version':1,'request_id':uuid.uuid4().hex}).status_code==409
    assert client.post(route+'/proxy/prompt',json={}).status_code==404
    uploaded=client.post(route+'/proxy/upload/image',files={'image':('a.png',b'fixture-image','image/png')});assert uploaded.status_code==200
    name=uploaded.json()['name'];preview=client.get(route+'/proxy/view?filename='+name);assert preview.status_code==200
    assert preview.headers['x-content-type-options']=='nosniff'
    client.post('/api/v1/logout');client.post('/api/v1/register',json={'username':'native_'+uuid.uuid4().hex[:8],'password':'fixture-password'})
    assert client.get(route+'/schema').status_code==404
    other,_=canvas(client,{'nodes':[{'id':'dir','kind':'director'}],'edges':[]})
    assert client.get('/api/v1/studio/canvases/'+other+'/director-native/dir/proxy/view?filename='+name).status_code==404

def test_imported_media_cannot_be_html(monkeypatch,tmp_path):
    (tmp_path/'input').mkdir();(tmp_path/'input'/'reference.html').write_text('<script>alert(1)</script>')
    monkeypatch.setattr(director_proxy,'folders',lambda:tmp_path)
    with pytest.raises(HTTPException):director_proxy.adopt('alice',{'imageFile':'reference.html'})

def test_pack_relative_path_is_not_prefixed_twice(monkeypatch,tmp_path):
    folder=tmp_path/'input'/'pack'/'pictures';folder.mkdir(parents=True);(folder/'a.png').write_bytes(b'fixture-image')
    monkeypatch.setattr(director_proxy,'folders',lambda:tmp_path)
    result=director_proxy.adopt('alice',{'imageFile':'pack/pictures/a.png','subfolder':'pack/pictures','type':'input'})
    assert result['imageFile'].startswith(director_proxy.prefix('alice')) and result['subfolder']==''
    assert director_proxy.media('alice',result['imageFile']).read_bytes()==b'fixture-image'
