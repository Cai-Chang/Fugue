"""Only expose the Director's CPU tools, with user-owned media and cache namespaces."""
import hashlib,io,json,os,shutil,time,uuid,zipfile,mimetypes
from pathlib import Path
import httpx
from fastapi import HTTPException,Request
from fastapi.responses import Response,FileResponse
from . import director_native as native
MEDIA_EXTS={'.jpg','.jpeg','.png','.webp','.bmp','.gif','.tif','.tiff','.mp4','.mov','.webm','.mkv','.avi','.m4v','.mpg','.mpeg','.mts','.ts','.wav','.mp3','.flac','.ogg','.m4a','.aac','.wma'}

def config():
    p=Path(os.environ.get('FUGUE_DIRECTOR_CONFIG','/data/bld/director/config.json'))
    return json.loads(p.read_text()) if p.is_file() else {}

def prefix(user):return 'u'+hashlib.sha256(user.encode()).hexdigest()[:32]+'_'

def folders():
    cfg=config()
    if not cfg.get('control_root'):raise HTTPException(503,'原生导演工具服务尚未配置')
    return Path(cfg['control_root'])

def input_path(base,name,subfolder=''):
    # Upstream packs store a full relative imageFile AND its subfolder.
    # A full path is already rooted at input; do not prepend the folder twice.
    return ((base/name) if len(Path(name).parts)>1 else (base/subfolder/name)).resolve()

def media(user,name,subfolder='',kind='input'):
    if kind!='input' or '\\' in name or '\\' in subfolder:raise HTTPException(403,'素材不可访问')
    base=folders()/'input';p=input_path(base,name,subfolder)
    if not p.is_relative_to(base.resolve()) or not p.name.startswith(prefix(user)) or not p.is_file():raise HTTPException(404,'素材不存在或不属于当前账号')
    return p

def validate_media(user,value):
    if isinstance(value,dict) and isinstance(value.get('timeline_data'),str):validate_media(user,json.loads(value['timeline_data'] or '{}'))
    for name,entry in native.media_paths(value):
        if media(user,name,entry.get('subfolder',''),entry.get('type','input')).suffix.lower() not in MEDIA_EXTS:raise HTTPException(422,'参考素材必须是图片、音频或视频')

def adopt(user,value):
    base=folders()/'input';mapping={}
    entries=[(name,entry,entry.get('subfolder','')) for name,entry in native.media_paths(value)]
    for name,entry,subfolder in entries:
        original=input_path(base,name,subfolder)
        if not original.is_relative_to(base.resolve()) or not original.is_file():continue
        if original.suffix.lower() not in MEDIA_EXTS:raise HTTPException(422,'导演包中的参考素材类型不受支持')
        if original not in mapping:
            target=base/(prefix(user)+uuid.uuid4().hex+original.suffix.lower());shutil.copyfile(original,target);target.chmod(0o600);mapping[original]=target.name
        for key in native.MEDIA_KEYS:
            if entry.get(key)==name:entry[key]=mapping[original]
        entry['subfolder']='';entry['type']='input'
    return value

def register(router,db,uid,owned):
    with db() as con:con.execute('CREATE TABLE IF NOT EXISTS director_pack_tokens(user_id TEXT,token TEXT,created REAL,PRIMARY KEY(user_id,token))')
    @router.api_route('/canvases/{cid}/director-native/{nid}/proxy/{route:path}',methods=['GET','POST'])
    async def proxy(cid:str,nid:str,route:str,request:Request):
        current=owned(cid,nid);base=folders();name=route.removeprefix('minimax/director/');user=uid();cache=native.namespace(user,cid,nid)
        if route=='view':
            q=request.query_params;p=media(user,q.get('filename',''),q.get('subfolder',''),q.get('type','input'))
            if p.suffix.lower() not in MEDIA_EXTS:raise HTTPException(404)
            content_type='video/mp2t' if p.suffix.lower() in ('.ts','.mts') else mimetypes.guess_type(p.name)[0] or 'application/octet-stream'
            return FileResponse(p,media_type=content_type,headers={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'})
        if route=='upload/image' or name=='upload_chunk':
            form=await request.form();upload=form.get('image' if route=='upload/image' else 'chunk')
            if not upload or not hasattr(upload,'read'):raise HTTPException(422,'缺少上传文件')
            ext=Path(str(form.get('filename') or getattr(upload,'filename','') or 'image.png')).suffix.lower()
            if ext not in MEDIA_EXTS|{'.zip'}:raise HTTPException(422,'不支持的媒体格式')
            folder=base/'input';folder.mkdir(parents=True,exist_ok=True)
            if name=='upload_chunk':
                token=hashlib.sha256((user+':'+str(form.get('upload_id',''))).encode()).hexdigest();idx=int(form.get('chunk_index',0));total=int(form.get('total_chunks',1))
                if not 0<=idx<total<=256:raise HTTPException(422,'上传分块无效')
                chunks=base/'temp'/'fugue_uploads'/token;chunks.mkdir(parents=True,exist_ok=True);p=chunks/str(idx)
            else:p=folder/(prefix(user)+uuid.uuid4().hex+ext)
            size=0
            with p.open('wb') as out:
                while block:=await upload.read(1024*1024):
                    size+=len(block)
                    if size>64*1024*1024:p.unlink(missing_ok=True);raise HTTPException(413,'每块上传最多64 MB')
                    out.write(block)
            p.chmod(0o600)
            if name=='upload_chunk':
                if idx+1<total:return {'status':'ok','chunk_index':idx}
                parts=[chunks/str(i) for i in range(total)]
                if not all(p.is_file() for p in parts) or sum(p.stat().st_size for p in parts)>1024**3:raise HTTPException(422,'分块缺失或文件超过1 GB')
                p=folder/(prefix(user)+uuid.uuid4().hex+ext)
                with p.open('wb') as out:
                    for part in parts:
                        with part.open('rb') as source:shutil.copyfileobj(source,out)
                shutil.rmtree(chunks);p.chmod(0o600)
            return {'name':p.name,'subfolder':'','type':'input'}
        if name=='list_input_media':
            exts={'image':{'.png','.jpg','.jpeg','.webp'},'video':{'.mp4','.mov','.webm','.mkv'},'audio':{'.wav','.mp3','.flac','.m4a','.ogg'}}.get(request.query_params.get('kind','image'),set())
            return {'items':[{'fileName':p.name,'relPath':p.name,'subfolder':'','type':'input','name':p.name} for p in (base/'input').glob(prefix(user)+'*') if p.suffix.lower() in exts][:500]}
        if route=='object_info/LoraLoader' and request.method=='GET':
            async with httpx.AsyncClient(trust_env=False,timeout=20) as client:
                response=await client.get(config().get('control_url','http://127.0.0.1:8194')+'/'+route);response.raise_for_status();return response.json()
        allowed={'probe_video','detect_shots','extract_reference_audio','prepare_reference_audio_chunk','first_pass_cache_status','clear_segment_cache','export_pack','download_pack','import_pack','lora_previews','lora_preview'}
        if name not in allowed:raise HTTPException(404,'该上游接口未开放')
        url=config().get('control_url','http://127.0.0.1:8194')+'/minimax/director/'+name
        async with httpx.AsyncClient(trust_env=False,timeout=180) as client:
            if request.method=='GET':
                params=dict(request.query_params)
                if name=='probe_video':validate_media(user,params)
                if name=='download_pack':
                    with db() as con:
                        if not con.execute('SELECT 1 FROM director_pack_tokens WHERE user_id=? AND token=?',(user,params.get('filename',''))).fetchone():raise HTTPException(404)
                response=await client.get(url,params=params)
            elif name=='import_pack':
                if 'multipart/form-data' in request.headers.get('content-type',''):
                    form=await request.form();pack=form.get('pack')
                    if not pack or not hasattr(pack,'read'):raise HTTPException(422,'缺少导演包')
                    raw=await pack.read(256*1024*1024+1)
                    if len(raw)>256*1024*1024:raise HTTPException(413,'直接上传导演包最多256 MB')
                else:
                    body=await request.json();p=media(user,body.get('filename',''),body.get('subfolder',''),body.get('type','input'))
                    if p.suffix!='.zip':raise HTTPException(422,'请选择导演包ZIP')
                    raw=p.read_bytes()
                try:
                    with zipfile.ZipFile(io.BytesIO(raw)) as z:
                        if len(z.infolist())>2000 or sum(i.file_size for i in z.infolist())>1024**3:raise ValueError('包内容超过限制')
                        for i in z.infolist():
                            if i.filename.startswith(('/','\\')) or '..' in i.filename.replace('\\','/').split('/') or (i.external_attr>>16)&0o170000==0o120000:raise ValueError('无效的包路径')
                except (ValueError,zipfile.BadZipFile) as exc:raise HTTPException(422,str(exc))
                response=await client.post(url,files={'pack':('pack.zip',raw,'application/zip')})
            else:
                body=await request.json()
                if not isinstance(body,dict) or len(json.dumps(body))>700000:raise HTTPException(422,'请求过大')
                validate_media(user,body)
                if name in ('first_pass_cache_status','clear_segment_cache'):
                    body.update(node_id='1',cache_name=cache)
                    if name=='clear_segment_cache':
                        with db() as con:
                            if con.execute("SELECT 1 FROM canvas_director_runs r JOIN video_jobs j ON j.id=r.job_id WHERE r.user_id=? AND r.canvas_id=? AND r.node_id=? AND j.state IN ('queued','running')",(user,cid,nid)).fetchone():raise HTTPException(409,'生成过程中不能清理该导演台的缓存')
                    elif current.get('director_state'):
                        state=native.validate_state(current['director_state']);w=state['widgets'];body.update({k:w[k] for k in ('task_type','global_prompt','total_frames','frame_rate','width','height','ref_max_size','seed','cfg','steps','sampler','scheduler','shift_video','shift_audio') if k in w});body['sigmas_linked']=bool(state.get('links',{}).get('sigmas'))
                        for key in ('refine','selflift','semantic_bridge'):
                            addon=state.get('addons',{}).get(key,{})
                            body[key]=({'enabled':True,**addon.get('widgets',{})} if addon.get('enabled') else None)
                        if body.get('refine'):body['refine'].update(has_sample_model=True,has_sigmas_tensor=body['refine'].get('mode')!='latent_upscale',has_upscale_model=bool(state.get('links',{}).get('upscale_model')))
                response=await client.post(url,json=body)
        if not response.is_success:raise HTTPException(response.status_code,response.text[:500])
        if 'application/json' not in response.headers.get('content-type',''):return Response(response.content,media_type=response.headers.get('content-type','application/octet-stream'))
        value=response.json()
        if name in ('import_pack','extract_reference_audio','prepare_reference_audio_chunk'):value=adopt(user,value)
        if name=='export_pack' and value.get('filename'):
            with db() as con:con.execute('INSERT OR REPLACE INTO director_pack_tokens VALUES(?,?,?)',(user,value['filename'],time.time()))
        return value
