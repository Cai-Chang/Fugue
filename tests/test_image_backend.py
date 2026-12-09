import asyncio,io,json,secrets
from pathlib import Path
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from app.main import app,db,ROOT
from app import image_backend as images,video_backend as media
from app.image_bridge import h3_graph

@pytest.mark.parametrize('model',['qwen-image','minimax-h3-image'])
def test_image_bindings_follow_explicit_asset_order_and_repeat_mentions(model):
    refs=[media.Reference(asset_id=f'{n:032x}',tag='图'+str(n)) for n in [1,2,10]]
    body=media.VideoRequest(kind='image',model=model,resolution='1080P' if model=='minimax-h3-image' else '720P',prompt='@图10中的角色放到@图1场景中，再保留@图10的衣服',references=refs)
    result=media.prepare(body,lambda aid:'/private/'+aid+'.png')
    assert [ref['tag'] for ref in result['references']]==['图1','图10']
    assert result['reference_paths']==['/private/'+refs[0].asset_id+'.png','/private/'+refs[2].asset_id+'.png']
    assert refs[1].asset_id not in json.dumps(result)
    assert result['compiled_prompt']==('<Picture 2>中的角色放到<Picture 1>场景中，再保留<Picture 2>的衣服' if model=='minimax-h3-image' else '图片2中的角色放到图片1场景中，再保留图片2的衣服')
    assert result['engine']==('minimax-h3-image' if model=='minimax-h3-image' else 'local-qwen-image-edit-2511')
    body.references=[];body.prompt='海边的灯塔';plain=media.prepare(body,lambda _:pytest.fail('Pure text must not access any image'))
    assert not plain['reference_paths']
    assert plain['engine']==('minimax-h3-image' if model=='minimax-h3-image' else 'local-qwen-image-2512')

def test_image_missing_duplicate_and_unused_references_are_not_silently_bound():
    aid='a'*32
    for prompt,refs in [('@图2',[media.Reference(asset_id=aid,tag='图1')]),('没有引用',[media.Reference(asset_id=aid,tag='图1')]),('@图1',[media.Reference(asset_id=aid,tag='图1'),media.Reference(asset_id=aid,tag='图2')])]:
        with pytest.raises(HTTPException):media.prepare(media.VideoRequest(kind='image',model='qwen-image',prompt=prompt,references=refs),lambda aid:'/private/'+aid)
    with pytest.raises(HTTPException):media.prepare(media.VideoRequest(kind='video',model='qwen-image',prompt='test'),lambda _:None)
    with pytest.raises(HTTPException):media.prepare(media.VideoRequest(kind='image',model='minimax-h3-int8',prompt='test'),lambda _:None)
    with pytest.raises(HTTPException):images.dimensions('2:1','2K')

@pytest.mark.parametrize('model,resolutions',[('qwen-image',['480P','720P','1080P','2K']),('minimax-h3-image',['1080P','2K','4K'])])
def test_per_model_resolution_caps_and_native_canvas_sizes(model,resolutions):
    info=next(item for item in images.models() if item['id']==model)
    assert info['resolutions']==resolutions
    assert info['ratios']==['21:9','16:9','4:3','1:1','3:4','9:16']
    default=media.prepare(media.VideoRequest(kind='image',model=model,prompt='真实摄影'),lambda _:None)
    assert default['resolution']==('720P' if model=='qwen-image' else '1080P')
    for ratio in info['ratios']:
        sizes=[images.dimensions(ratio,resolution,model) for resolution in resolutions]
        areas=[width*height for width,height in sizes]
        assert areas==sorted(set(areas)),(model,ratio,sizes)
        for resolution,(width,height) in zip(resolutions,sizes):
            body=media.VideoRequest(kind='image',model=model,prompt='真实摄影，庭院与人物，保留自然皮肤纹理。',ratio=ratio,resolution=resolution)
            prepared=media.prepare(body,lambda _:pytest.fail('Text generation has no assets'))
            assert (prepared['width'],prepared['height'])==(width,height)
            assert prepared['compiled_prompt']==body.prompt
            assert info['canvas_sizes'][resolution][ratio]==(width,height)
    for unsupported in (['4K','768P'] if model=='qwen-image' else ['480P','720P','768P']):
        with pytest.raises(HTTPException):media.prepare(media.VideoRequest(kind='image',model=model,prompt='test',resolution=unsupported),lambda _:None)
    assert images.dimensions('16:9','2K',model)==(2560,1440)
    if model=='qwen-image':assert images.dimensions('16:9','720P',model)==(1280,720)
    else:assert images.dimensions('16:9','4K',model)==(4096,2304)

def test_h3_image_uses_image_checkpoint_and_ordered_image_conditioning():
    graph=h3_graph('<Picture 2> in <Picture 1>',['first.png','second.png'],1024,1024,9)
    assert graph['model']['inputs']['unet_name']=='minimax_h3_image_bf16_pdd6.safetensors'
    assert graph['condition']['class_type']=='MiniMaxH3ImageConditioning'
    assert graph['condition']['inputs']['images']=={'image_1':['ref1',0],'image_2':['ref2',0]}
    assert graph['ref2']['inputs']['image']=='second.png'
    assert graph['sample']['inputs']['steps']==6
    assert graph['sample']['inputs']['sampler_name']=='lcm'
    assert graph['sample']['inputs']['scheduler']=='simple'
    assert graph['sample']['inputs']['cfg']==1.0
    assert not any('Video' in node['class_type'] for node in graph.values())

def test_image_jobs_history_output_owner_and_regeneration(monkeypatch):
    from PIL import Image
    monkeypatch.setattr(images,'configured',lambda:True);monkeypatch.setattr(media,'configured',lambda:True)
    async def idle_worker(*args):await asyncio.sleep(3600)
    monkeypatch.setattr(media,'worker',idle_worker)
    with TestClient(app,client=('image-test',55000)) as client:
        assert client.get('/api/v1/video/models').status_code==401
        client.headers.update({'X-Music-Client':'web'})
        assert client.post('/api/v1/register',json={'username':'image_'+secrets.token_hex(4),'password':'test-image-password'}).status_code==201
        available=client.get('/api/v1/video/models').json()['models']
        assert {model['id'] for model in available if model['kind']=='image'}=={'qwen-image','minimax-h3-image'}
        image=io.BytesIO();Image.new('RGB',(16,16),'red').save(image,'PNG')
        aid=client.post('/api/v1/video/references',files={'file':('test.png',image.getvalue(),'image/png')}).json()['id']
        body={'kind':'image','model':'qwen-image','prompt':'把@图1的小球改为蓝色','ratio':'1:1','resolution':'480P','references':[{'asset_id':aid,'tag':'图1'}]}
        parsed=client.post('/api/v1/video/interpret',json=body)
        assert parsed.status_code==200 and parsed.json()['bindings']==[{'asset_id':aid,'tag':'图1','role':'reference'}]
        created=client.post('/api/v1/video/jobs',json=body);assert created.status_code==202,created.text
        jid=created.json()['id'];detail=client.get('/api/v1/video/jobs/'+jid).json()
        assert detail['kind']=='image' and detail['engine']=='local-qwen-image-edit-2511'
        assert detail['width']==detail['height']==480
        assert client.post('/api/v1/video/jobs',json=body).status_code==409
        assert client.get('/api/v1/video/history?kind=image').json()['total']==1
        assert client.get('/api/v1/video/history?kind=video').json()['total']==0
        output=ROOT/'image-endpoint-test.png';Image.new('RGB',(480,480),'blue').save(output)
        with db() as con:con.execute("UPDATE video_jobs SET state='succeeded',stage='生成完成',output=? WHERE id=?",(str(output),jid))
        for suffix in ['/output','/output?download=true','/poster']:
            response=client.get('/api/v1/video/jobs/'+jid+suffix);assert response.status_code==200 and response.headers['content-type']=='image/png'
            assert response.content.startswith(b'\x89PNG')
        assert '.png' in client.get('/api/v1/video/jobs/'+jid+'/output?download=true').headers['content-disposition']
        client.delete('/api/v1/video/references/'+aid)
        assert client.post('/api/v1/video/jobs',json=body).status_code==404
        copied=client.post('/api/v1/video/jobs/'+jid+'/references').json()['references'];assert copied[0]['asset_id']!=aid
        retry=client.post('/api/v1/video/jobs/'+jid+'/regenerate');assert retry.status_code==202
        child=client.get('/api/v1/video/jobs/'+retry.json()['id']).json();assert child['kind']=='image' and child['model']=='qwen-image'
        client.post('/api/v1/video/jobs/'+child['id']+'/cancel')
        client.post('/api/v1/logout');assert client.post('/api/v1/register',json={'username':'image_other_'+secrets.token_hex(4),'password':'test-image-password'}).status_code==201
        assert client.get('/api/v1/video/history?kind=image').json()['total']==0
        assert client.get('/api/v1/video/jobs/'+jid+'/output').status_code==404
        assert client.post('/api/v1/video/jobs/'+jid+'/regenerate').status_code==404
