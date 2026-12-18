"""Owner-scoped canvases and a library of existing creative resources."""
import io,json,mimetypes,secrets,time,uuid
from pathlib import Path
from typing import Literal
from fastapi import APIRouter,Depends,HTTPException,Query,UploadFile,File
from fastapi.responses import FileResponse
from pydantic import BaseModel,Field,ConfigDict,model_validator
from . import accounts
from .canvas_workflow import ImageSettings,CanvasEdge,validate_graph,register_routes
from .storyboard import Shot,ShotAsset
from .canvas_video import VideoSettings
from .canvas_concat import ConcatSettings
from .motion_backend import MotionSettings,Binding

def initialize(db):
    from . import canvas_director
    canvas_director.initialize(db)
    from . import motion_backend
    motion_backend.initialize(db)
    from . import spatial_backend
    spatial_backend.initialize(db)
    from . import canvas_exchange
    canvas_exchange.initialize(db)
    from . import resource_provenance
    resource_provenance.initialize(db)
    from . import canvas_video
    canvas_video.initialize(db)
    from . import canvas_concat
    canvas_concat.initialize(db)
    with db() as con:
        con.executescript('''CREATE TABLE IF NOT EXISTS studio_canvases(id TEXT PRIMARY KEY,user_id TEXT NOT NULL,title TEXT NOT NULL,document TEXT NOT NULL,version INTEGER NOT NULL DEFAULT 0,created REAL NOT NULL,updated REAL NOT NULL);
        CREATE INDEX IF NOT EXISTS studio_canvas_owner ON studio_canvases(user_id,updated);
        CREATE TABLE IF NOT EXISTS studio_assets(id TEXT PRIMARY KEY,user_id TEXT NOT NULL,name TEXT NOT NULL,path TEXT NOT NULL,created REAL NOT NULL);''')
        con.execute('CREATE TABLE IF NOT EXISTS canvas_image_runs(id TEXT PRIMARY KEY,user_id TEXT NOT NULL,canvas_id TEXT NOT NULL,node_id TEXT NOT NULL,source_version INTEGER NOT NULL,job_id TEXT NOT NULL,request_id TEXT NOT NULL,fingerprint TEXT NOT NULL,snapshot TEXT NOT NULL,created REAL NOT NULL,UNIQUE(user_id,request_id))')

class CanvasNode(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    id:str=Field(pattern=r'^[a-zA-Z0-9_-]{1,64}$')
    kind:Literal['director','note','style','storyboard','image_generator','video_generator','video_concat','spatial','motion_finish','image','video','audio']='note'
    x:float=Field(default=0,ge=-1000000,le=1000000)
    y:float=Field(default=0,ge=-1000000,le=1000000)
    width:int=Field(default=300,ge=180,le=1600)
    height:int|None=Field(default=None,ge=120,le=1600)
    text:str=Field(default='',max_length=6000)
    director_override:bool=False
    director_state:dict|None=None
    director_choices:dict[str,str]=Field(default_factory=dict,max_length=12)
    shots:list[Shot]=Field(default_factory=list,max_length=40)
    active_shot_id:str|None=Field(default=None,pattern=r'^[a-zA-Z0-9_-]{1,64}$')
    storyboard_count:int=Field(default=0,ge=0,le=40)
    storyboard_duration:float=Field(default=0,ge=0,le=60)
    settings:ImageSettings|None=None
    video_settings:VideoSettings|None=None
    video_assets:list[ShotAsset]=Field(default_factory=list,max_length=8)
    actual_prompt:str|None=Field(default=None,max_length=6000)
    concat_settings:ConcatSettings|None=None
    concat_assets:list[ShotAsset]=Field(default_factory=list,max_length=40)
    concat_order:list[str]=Field(default_factory=list,max_length=40)
    motion_settings:MotionSettings|None=None
    motion_refs:list[Binding]=Field(default_factory=list,max_length=8)
    motion_control_id:str|None=Field(default=None,pattern=r'^[a-f0-9]{32}$')
    run_id:str|None=Field(default=None,pattern=r'^[a-f0-9]{32}$')
    resource:str|None=Field(default=None,pattern=r'^(upload|reference|generated|music):[a-f0-9-]{1,64}$')
    @model_validator(mode='after')
    def resource_type(self):
        if self.director_state is not None:
            if self.kind!='director':raise ValueError('导演时间轴仅限导演台')
            from .director_native import validate_state
            self.director_state=validate_state(self.director_state)
        if self.kind!='director' and self.director_override:raise ValueError('导演镜头覆盖仅限导演台')
        if self.kind!='director' and self.director_choices:raise ValueError('导演候选仅限导演台')
        if any(len(k)>64 or len(v)!=32 or any(c not in '0123456789abcdef' for c in v) for k,v in self.director_choices.items()):raise ValueError('导演候选编号无效')
        if self.kind!='motion_finish' and (self.motion_settings or self.motion_refs or self.motion_control_id):raise ValueError('运动控制参数仅限白模转成片节点')
        if 0<self.storyboard_duration<.5:raise ValueError('单镜时长至少0.5秒')
        if self.kind not in ('storyboard','director') and (self.shots or self.active_shot_id):raise ValueError('只有分镜节点支持镜头表')
        if self.kind!='storyboard' and (self.storyboard_count or self.storyboard_duration):raise ValueError('分镜参数仅限分镜节点')
        if len({s.id for s in self.shots})!=len(self.shots):raise ValueError('镜头编号重复')
        if self.active_shot_id and self.active_shot_id not in {s.id for s in self.shots}:raise ValueError('选中的镜头不存在')
        if self.kind=='storyboard' and self.resource:raise ValueError('分镜节点不能隐藏素材引用')
        if self.kind in ('image','video','audio') and not self.resource:raise ValueError('素材节点缺少资源')
        if self.kind in ('note','style') and self.resource:raise ValueError('文字节点不能隐藏素材引用')
        if self.kind!='image_generator' and self.settings:raise ValueError('图片参数仅限图片生成节点')
        if self.kind not in ('image_generator','video_generator','video_concat') and self.run_id:raise ValueError('生成任务仅限生成节点')
        if self.kind not in ('video_generator','director') and (self.video_settings or self.video_assets):raise ValueError('视频参数仅限视频生成节点')
        if self.kind!='video_generator' and self.actual_prompt is not None:raise ValueError('最终视频提示词仅限视频节点')
        if any(a.kind!='image' for a in self.video_assets):raise ValueError('视频参考只能关联图片')
        if self.kind!='video_concat' and (self.concat_settings or self.concat_assets or self.concat_order):raise ValueError('拼接参数仅限拼接节点')
        if any(a.kind!='video' for a in self.concat_assets):raise ValueError('拼接只能关联视频')
        if len(self.concat_order)!=len(set(self.concat_order)) or any(len(k)>160 or not k.startswith(('node:','asset:')) for k in self.concat_order):raise ValueError('拼接排序无效')
        return self

class GuideState(BaseModel):
    model_config=ConfigDict(extra='forbid')
    open:bool=False
    step:int=Field(default=1,ge=1,le=5)
    skipped:bool=False

class CanvasDocument(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    guide:GuideState|None=None
    nodes:list[CanvasNode]=Field(default_factory=list,max_length=100)
    edges:list[CanvasEdge]=Field(default_factory=list,max_length=200)
    pan_x:float=Field(default=0,ge=-1000000,le=1000000)
    pan_y:float=Field(default=0,ge=-1000000,le=1000000)
    zoom:float=Field(default=1,ge=.15,le=3)
    @model_validator(mode='after')
    def unique_nodes(self):
        if len({node.id for node in self.nodes})!=len(self.nodes):raise ValueError('节点编号重复')
        if sum(len(n.shots) for n in self.nodes)>200:raise ValueError('每张画布最多200个镜头')
        validate_graph(self.nodes,self.edges)
        for node in self.nodes:
            if node.kind=='video_concat':
                valid={'node:'+e.source for e in self.edges if e.target==node.id}|{'asset:'+a.key for a in node.concat_assets}
                node.concat_order=[k for k in node.concat_order if k in valid]
        return self

class NewCanvas(BaseModel):
    title:str=Field(default='未命名画境',min_length=1,max_length=80)
class SaveCanvas(NewCanvas):
    version:int=Field(ge=0)
    document:CanvasDocument

def router_for(root,db,require_session):
    router=APIRouter(prefix='/api/v1/studio',dependencies=[Depends(require_session)])
    def uid():return accounts.current_user.get()['id']
    def canvas(cid,con):
        row=con.execute('SELECT * FROM studio_canvases WHERE id=? AND user_id=?',(cid,uid())).fetchone()
        if not row:raise HTTPException(404,'画境不存在或无权访问')
        return row
    def resolve(key,con):
        try:source,aid=key.split(':',1)
        except ValueError:raise HTTPException(404,'素材不存在') from None
        from .asset_center import require_available
        if source in ('music','generated'):require_available(con,source,aid)
        if source=='upload':row=con.execute('SELECT * FROM studio_assets WHERE id=? AND user_id=?',(aid,uid())).fetchone();kind='image'
        elif source=='reference':row=con.execute('SELECT * FROM video_assets WHERE id=? AND user_id=? AND id NOT IN (SELECT id FROM video_removed_assets)',(aid,uid())).fetchone();kind='image'
        elif source=='generated':
            row=con.execute("SELECT * FROM video_jobs WHERE id=? AND user_id=? AND state='succeeded'",(aid,uid())).fetchone()
            if row:
                value=json.loads(row['input']);row=dict(row);row['path']=row['output'];row['name']=value['prompt'][:80];kind=value.get('kind','video')
        elif source=='music':
            row=con.execute('SELECT a.* FROM assets a JOIN project_owners p ON p.project_id=a.project_id WHERE a.id=? AND p.user_id=? AND a.project_id NOT IN (SELECT project_id FROM deleted_projects)',(aid,uid())).fetchone()
            kind='audio'
        else:row=None
        if not row or not Path(row['path']).is_file():raise HTTPException(404,'素材已移除或不可用')
        path=Path(row['path']);mime=mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
        if kind not in ['image','video','audio'] or not mime.startswith(kind+'/'):raise HTTPException(404,'此素材类型暂不可用')
        return {'key':key,'kind':kind,'name':row['name'] or path.name,'path':str(path),'mime':mime,'created':row['created']}
    def public(item):
        source,aid=item['key'].split(':',1);url=f'/api/v1/studio/assets/{source}/{aid}/content'
        return {key:item[key] for key in ['key','kind','name','created']}|{'url':url,'poster':('/api/v1/video/jobs/'+aid+'/poster') if source=='generated' else url}
    @router.get('/canvases')
    def canvases(offset:int=Query(0,ge=0),limit:int=Query(24,ge=1,le=60),q:str=Query('',max_length=80)):
        with db() as con:
            where='user_id=? AND instr(lower(title),lower(?))>0';params=(uid(),q.strip())
            total=con.execute('SELECT COUNT(*) FROM studio_canvases WHERE '+where,params).fetchone()[0]
            rows=con.execute('SELECT id,title,version,created,updated FROM studio_canvases WHERE '+where+' ORDER BY updated DESC LIMIT ? OFFSET ?',(*params,limit,offset))
            return {'total':total,'items':[dict(row) for row in rows]}
    @router.post('/canvases',status_code=201)
    def create(body:NewCanvas):
        cid=uuid.uuid4().hex;now=time.time();document=CanvasDocument().model_dump()
        with db() as con:con.execute('INSERT INTO studio_canvases VALUES(?,?,?,?,?,?,?)',(cid,uid(),body.title.strip() or '未命名画境',json.dumps(document),0,now,now))
        return {'id':cid,'version':0}
    @router.get('/canvases/{cid}')
    def get_canvas(cid:str):
        with db() as con:
            row=canvas(cid,con);document=json.loads(row['document'])
            for node in document['nodes']:
                if node.get('resource'):
                    try:node['asset']=public(resolve(node['resource'],con))
                    except HTTPException:node['asset']=None
        return {key:row[key] for key in ['id','title','version','created','updated']}|{'document':document}
    @router.put('/canvases/{cid}')
    def save(cid:str,body:SaveCanvas):
        with db() as con:
            con.execute('BEGIN IMMEDIATE');row=canvas(cid,con)
            if row['version']!=body.version:raise HTTPException(409,'此画境已在其他窗口更新，请刷新后再编辑；当前内容尚未覆盖')
            previous={node['resource'] for node in json.loads(row['document'])['nodes'] if node.get('resource')}
            previous_shots={a['key'] for node in json.loads(row['document'])['nodes'] for shot in node.get('shots',[]) for a in shot.get('assets',[])}|{a['key'] for node in json.loads(row['document'])['nodes'] for a in node.get('video_assets',[])+node.get('concat_assets',[])}
            for node in body.document.nodes:
                for group in [s.assets for s in node.shots]+[node.video_assets,node.concat_assets]:
                    for asset in group:
                        try:
                            resolved=resolve(asset.key,con)
                            if resolved['kind']!=asset.kind:raise HTTPException(422,'分镜关联素材类型不符')
                        except HTTPException as error:
                            if error.status_code!=404 or asset.key not in previous_shots:raise
                if node.resource:
                    try:
                        resource=resolve(node.resource,con)
                        if resource['kind']!=({'image_generator':'image','video_generator':'video','video_concat':'video','motion_finish':'video'}.get(node.kind,node.kind)):raise HTTPException(422,'节点类型与素材不符')
                    except HTTPException as error:
                        if error.status_code!=404 or node.resource not in previous:raise
            now=time.time();version=body.version+1
            con.execute('UPDATE studio_canvases SET title=?,document=?,version=?,updated=? WHERE id=? AND user_id=?',(body.title.strip() or '未命名画境',json.dumps(body.document.model_dump(),ensure_ascii=False),version,now,cid,uid()))
        return {'id':cid,'version':version,'updated':now}
    @router.delete('/canvases/{cid}')
    def remove(cid:str):
        with db() as con:
            canvas(cid,con);con.execute('DELETE FROM studio_canvas_shares WHERE canvas_id=? AND user_id=?',(cid,uid()));con.execute('DELETE FROM studio_canvases WHERE id=? AND user_id=?',(cid,uid()))
        return {'ok':True}
    from . import canvas_director,director_ui
    canvas_director.register(router,root,db,uid,canvas,resolve,public)
    director_ui.register(router,root,db,uid,canvas,resolve,public)
    from .storyboard import register as register_storyboard
    register_storyboard(router,root,db,uid,canvas)
    from .canvas_video import register as register_video
    register_video(router,root,db,uid,canvas,resolve,public)
    from .canvas_concat import register as register_concat
    register_concat(router,root,db,uid,canvas,resolve,public)
    @router.get('/assets')
    def assets(offset:int=Query(0,ge=0),limit:int=Query(18,ge=1,le=60),kind:Literal['all','image','video','audio']='all',q:str=Query('',max_length=100)):
        # SQL does pagination across sources; filesystem paths never reach clients.
        with db() as con:
            sql="""SELECT * FROM (
            SELECT 'upload:'||id AS key,'image' AS kind,name,created FROM studio_assets WHERE user_id=?
            UNION ALL SELECT 'reference:'||id,'image',name,created FROM video_assets WHERE user_id=? AND id NOT IN(SELECT id FROM video_removed_assets) AND id NOT IN(SELECT id FROM video_internal_refs)
            UNION ALL SELECT 'generated:'||id,COALESCE(json_extract(input,'$.kind'),'video'),substr(json_extract(input,'$.prompt'),1,80),created FROM video_jobs WHERE user_id=? AND state='succeeded'
            UNION ALL SELECT 'music:'||a.id,'audio',a.name,a.created FROM assets a JOIN project_owners p ON p.project_id=a.project_id WHERE p.user_id=? AND a.project_id NOT IN(SELECT project_id FROM deleted_projects) AND (lower(a.path) LIKE '%.wav' OR lower(a.path) LIKE '%.mp3' OR lower(a.path) LIKE '%.flac' OR lower(a.path) LIKE '%.ogg')
            ) WHERE key NOT IN (SELECT source||':'||asset_id FROM asset_bin)
            AND key NOT IN (SELECT 'music:'||d.asset_id FROM asset_derivatives d JOIN asset_bin b ON b.source='music' AND b.asset_id=d.source_id)
            AND (?='all' OR kind=?) AND instr(lower(name),lower(?))>0"""
            params=(uid(),uid(),uid(),uid(),kind,kind,q.strip());total=con.execute('SELECT COUNT(*) FROM ('+sql+')',params).fetchone()[0];items=[]
            for row in con.execute(sql+' ORDER BY created DESC,key DESC LIMIT ? OFFSET ?',(*params,limit,offset)):
                try:items.append(public(resolve(row['key'],con)))
                except HTTPException:continue
        return {'items':items,'total':total}
    @router.get('/assets/{source}/{aid}/content')
    def content(source:str,aid:str,download:bool=False):
        with db() as con:item=resolve(source+':'+aid,con)
        return FileResponse(item['path'],media_type=item['mime'],filename=(item['name'][:80]+Path(item['path']).suffix) if download else None,headers={'Cache-Control':'private, no-store'})
    @router.post('/assets',status_code=201)
    async def upload(file:UploadFile=File(...)):
        from PIL import Image,ImageOps,UnidentifiedImageError
        data=await file.read(30*1024*1024+1)
        if len(data)>30*1024*1024:raise HTTPException(413,'图片不能超过30MB')
        try:
            with Image.open(io.BytesIO(data)) as image:
                if image.format not in ['PNG','JPEG','WEBP'] or image.width*image.height>20_000_000:raise ValueError()
                image=ImageOps.exif_transpose(image).convert('RGB');image.load()
        except (UnidentifiedImageError,OSError,ValueError,Image.DecompressionBombError):raise HTTPException(422,'请选择有效的PNG、JPEG或WebP图片，最大2000万像素') from None
        aid=uuid.uuid4().hex;folder=root/'studio'/'assets'/uid();folder.mkdir(parents=True,exist_ok=True);path=folder/(aid+'.png');image.save(path,'PNG');path.chmod(0o600)
        with db() as con:
            con.execute('INSERT INTO studio_assets VALUES(?,?,?,?,?)',(aid,uid(),Path(file.filename or '图片').name[:120],str(path),time.time()));return public(resolve('upload:'+aid,con))
    @router.post('/assets/{source}/{aid}/reference',status_code=201)
    def reference(source:str,aid:str):
        from PIL import Image
        with db() as con:item=resolve(source+':'+aid,con)
        if item['kind']!='image':raise HTTPException(422,'仅图片可以作为参考图')
        new=uuid.uuid4().hex;folder=root/'video'/'references'/uid();folder.mkdir(parents=True,exist_ok=True);path=folder/(new+'.png')
        with Image.open(item['path']) as image:
            if image.width*image.height>20_000_000:raise HTTPException(422,'参考图不能超过2000万像素')
            image.convert('RGB').save(path,'PNG')
        path.chmod(0o600)
        with db() as con:
            con.execute('INSERT INTO video_assets(id,user_id,name,path,created) VALUES(?,?,?,?,?)',(new,uid(),item['name'],str(path),time.time()))
            from .resource_provenance import mark
            mark(con,new,uid(),source+':'+aid)
        return {'asset_id':new,'name':item['name']}
    register_routes(router,root,db,uid,canvas,resolve,public)
    from . import spatial_backend
    spatial_backend.register(router,root,db,uid,canvas)
    from . import motion_backend
    motion_backend.register(router,root,db,uid,canvas,resolve,public)
    from . import canvas_exchange
    canvas_exchange.register_private(router,db,uid,canvas,resolve,CanvasDocument)
    combined=APIRouter();combined.include_router(router);combined.include_router(canvas_exchange.public_router(db,resolve))
    return combined
