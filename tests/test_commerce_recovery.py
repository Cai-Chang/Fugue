import asyncio
import json
import secrets
from fastapi.testclient import TestClient
from app import main,video_backend as vb


def test_commerce_history_and_draft_retry_are_private(monkeypatch):
    async def idle(*args):
        await asyncio.sleep(3600)
    monkeypatch.setattr(vb,'worker',idle)
    monkeypatch.setattr(vb,'configured',lambda:True)
    monkeypatch.setattr(vb,'highres_ready',lambda:True)
    with TestClient(main.app) as client:
        client.headers.update({'X-Music-Client':'web'})
        def register():
            assert client.post('/api/v1/register',json={'username':'shop'+secrets.token_hex(5),'password':'example-test-password'}).status_code==201
        register()
        url='/api/v1/video/jobs'
        history='/api/v1/video/history?commerce=true'
        body={'prompt':'玻璃香水瓶','seed':999,'resolution':'2K','duration':15}
        normal=client.post(url,json=body).json()['id']
        client.post(url+'/'+normal+'/cancel')
        assert client.get(history).json()['total']==0
        assert client.post(url,json=dict(body,commerce='poster')).status_code==422
        jid=client.post(url,json=dict(body,commerce='ad')).json()['id']
        source=url+'/'+jid
        path=main.ROOT/'video'/'jobs'/jid/'draft-768p.mp4'
        path.parent.mkdir(parents=True)
        path.write_bytes(b'private-video'*50)
        assert client.get(source+'/draft').status_code==404
        with main.db() as con:
            con.execute("UPDATE video_jobs SET state='failed',progress=60,error='batch_size to a large number' WHERE id=?",(jid,))
        record=client.get(history).json()['items'][0]
        assert record['draft_ready'] and '显存不足' in record['error']
        assert client.get(source+'/draft').content==path.read_bytes()
        retry=client.post(source+'/resume-hd')
        assert retry.status_code==202
        assert client.post(source+'/resume-hd').status_code==409
        new=retry.json()['id']
        assert (path.parent.parent/new/path.name).read_bytes()==path.read_bytes()
        assert client.get(url+'/'+new).json()['seed']==999
        client.post(url+'/'+new+'/cancel')
        fresh=client.post(url+'/'+new+'/regenerate').json()['id']
        with main.db() as con:
            data=json.loads(con.execute('SELECT input FROM video_jobs WHERE id=?',(fresh,)).fetchone()[0])
        assert data['seed']!=999 and not data.get('resume_hd')
        client.post(url+'/'+fresh+'/cancel')
        client.post('/api/v1/logout')
        register()
        assert client.get(history).json()['total']==0
        assert client.get(source+'/draft').status_code==404
        assert client.post(source+'/resume-hd').status_code==404


def test_only_rebalance_safe_white_margins(tmp_path):
    from app.product_layout import center_white_product
    from PIL import Image
    path=tmp_path/'image.png'
    image=Image.new('RGB',(300,300),'white')
    image.paste('navy',(150,40,250,260))
    image.save(path)
    assert center_white_product(path)
    with Image.open(path) as result:
        assert result.size==(300,300)
        assert result.crop((100,40,200,260)).getcolors()==[(22000,(0,0,128))]
    for other in [Image.new('RGB',(300,300),'orange'),image]:
        other.paste('blue',(0,100,40,130))
        other.save(path)
        before=path.read_bytes()
        assert not center_white_product(path)
        assert path.read_bytes()==before
