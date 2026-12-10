import io,json,secrets,time,uuid
from pathlib import Path
import pytest
from PIL import Image
from app.main import db,ROOT
from test_studio_workspace import client

def completed(client,kind='image',state='succeeded',prompt='校园操场与纸飞机'):
    name=client.get('/api/v1/me').json()['username']
    with db() as con:uid=con.execute('SELECT id FROM users WHERE username=?',(name,)).fetchone()['id']
    jid=uuid.uuid4().hex;folder=ROOT/'video/jobs'/jid;folder.mkdir(parents=True);output=folder/('image.png' if kind=='image' else 'video.mp4')
    if kind=='image':Image.new('RGB',(64,48),'#c4b29a').save(output,'PNG')
    else:
        output.write_bytes(b'fixture-video-content');Image.new('RGB',(64,48),'#c4b29a').save(folder/'poster.jpg','JPEG')
    value={'kind':kind,'model':'qwen-image' if kind=='image' else 'minimax-h3-int8','prompt':prompt,'ratio':'4:3','resolution':'480P','duration':5,'seed':208,'width':64,'height':48,'references':[{'asset_id':'a'*32,'tag':'图1','role':'reference'}],'reference_paths':['/private/DO_NOT_LEAK.png'],'first':'/private/secret.png','canvas_workflow':{'secret':'DO_NOT_LEAK'},'api_key':'DO_NOT_LEAK'}
    with db() as con:con.execute('INSERT INTO video_jobs(id,user_id,state,stage,input,created,updated,output) VALUES(?,?,?,?,?,?,?,?)',(jid,uid,state,'测试生成完成',json.dumps(value),time.time(),time.time(),str(output)))
    return jid,output

def publish(client,jid,title='我的校园影像'):
    return client.post('/api/v1/gallery/posts',json={'job_id':jid,'title':title,'caption':'一次温暖的创作','acknowledged':True})

def test_only_explicit_completed_own_work_can_be_published(client):
    jid,output=completed(client);assert client.get('/api/v1/gallery/posts').json()['total']==0
    assert client.post('/api/v1/gallery/posts',json={'job_id':jid,'title':'test'}).status_code==422
    assert client.post('/api/v1/gallery/posts',json={'job_id':jid,'title':'test','acknowledged':False}).status_code==422
    pending,_=completed(client,state='running');assert publish(client,pending).status_code==404
    assert publish(client,jid,' ').status_code==422
    response=publish(client,jid);assert response.status_code==201,response.text
    post=response.json();assert post['mine'] and post['kind']=='image'
    assert 'DO_NOT_LEAK' not in json.dumps(post) and 'job_id' not in post and 'path' not in json.dumps(post)
    assert publish(client,jid).json()['id']==post['id']
    assert client.get('/api/v1/gallery/posts?mine=true').json()['total']==1
    recipe=client.get('/api/v1/gallery/posts/'+post['id']+'/recipe').json();assert not recipe['references_included'] and recipe['recipe']['seed']==208 and recipe['recipe']['reference_count']==1
    assert recipe['recipe']['reference_tags']==['图1'] and 'asset_id' not in json.dumps(recipe)
    assert client.get(post['url']).headers['content-type']=='image/png'
    assert client.get(post['poster']).status_code==200

def test_other_accounts_can_view_published_recipe_not_private_jobs(client):
    jid,output=completed(client);post=publish(client,jid).json();client.post('/api/v1/logout')
    assert client.get('/api/v1/gallery/posts').status_code==401 and client.get(post['url']).status_code==401
    client.post('/api/v1/register',json={'username':'viewer_'+secrets.token_hex(4),'password':'gallery-test-password'})
    result=client.get('/api/v1/gallery/posts').json();assert any(p['id']==post['id'] and not p['mine'] for p in result['items'])
    assert client.get('/api/v1/gallery/posts?mine=true').json()['total']==0
    assert client.get(post['url']).status_code==200
    assert client.get('/api/v1/video/jobs/'+jid).status_code==404
    assert client.delete('/api/v1/gallery/posts/'+post['id']).status_code==404
    assert publish(client,jid).status_code==404

def test_filter_pagination_withdraw_and_original_preserved(client):
    a,path=completed(client,prompt='校园光影');image=publish(client,a,'校园').json();b,_=completed(client,kind='video',prompt='雨夜');video=publish(client,b,'雨夜视频').json()
    result=client.get('/api/v1/gallery/posts?mine=true&limit=1').json();assert result['total']==2 and result['counts']=={'all':2,'image':1,'video':1} and len(result['items'])==1
    assert client.get('/api/v1/gallery/posts?mine=true&kind=image').json()['items'][0]['id']==image['id']
    assert client.get('/api/v1/gallery/posts?q=雨夜').json()['total']==1
    assert client.get('/api/v1/gallery/posts?mine=true&offset=1&limit=1').json()['total']==2
    assert client.get(video['url']).headers['content-type']=='video/mp4'
    assert client.get(video['poster']).headers['content-type']=='image/jpeg'
    assert client.delete('/api/v1/gallery/posts/'+image['id']).status_code==200
    assert client.get(image['url']).status_code==404 and client.get('/api/v1/gallery/posts/'+image['id']+'/recipe').status_code==404
    assert path.is_file() and client.get('/api/v1/video/jobs/'+a).status_code==200
    assert client.get('/api/v1/gallery/posts?mine=true').json()['total']==1
