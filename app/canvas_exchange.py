"""Bounded imports and revocable read-only canvas snapshots."""
import copy,hashlib,hmac,json,re,secrets,time,uuid
from pathlib import Path
from fastapi import APIRouter,Header,HTTPException,UploadFile,File
from fastapi.responses import FileResponse,JSONResponse
from pydantic import BaseModel,Field,ValidationError
from . import accounts

def initialize(db):
    with db() as con:
        con.execute('''CREATE TABLE IF NOT EXISTS studio_canvas_shares(
        id TEXT PRIMARY KEY,canvas_id TEXT NOT NULL,user_id TEXT NOT NULL,token_hash TEXT NOT NULL,
        document TEXT NOT NULL,title TEXT NOT NULL,expires REAL NOT NULL,revoked INTEGER NOT NULL DEFAULT 0,
        created REAL NOT NULL,include_media INTEGER NOT NULL)''')
        con.execute('CREATE INDEX IF NOT EXISTS studio_share_canvas ON studio_canvas_shares(canvas_id,user_id)')

class ShareRequest(BaseModel):
    version:int=Field(ge=0)
    days:int=Field(default=7,ge=1,le=30)
    include_media:bool=True

def register_private(router,db,uid,canvas,resolve,Document):
    @router.post('/canvas-imports',status_code=201)
    async def import_canvas(file:UploadFile=File(...)):
        raw=await file.read(4*1024*1024+1)
        if len(raw)>4*1024*1024:raise HTTPException(413,'画布文件最大4MB')
        try:
            payload=json.loads(raw.decode('utf-8-sig'))
            if not isinstance(payload,dict) or not isinstance(payload.get('document'),dict):raise ValueError()
            doc=copy.deepcopy(payload['document']);title=payload.get('title','导入的画境')
            if not isinstance(title,str) or len(title)>80:raise ValueError()
            # Public/export metadata is descriptive only. No paths/URLs are fetched.
            for item in doc.get('nodes',[]):item.pop('asset',None);item.pop('run_id',None);item.pop('director_choices',None);item.pop('director_state',None)
            value=Document.model_validate(doc)
        except (ValueError,TypeError,AttributeError,UnicodeError,RecursionError,ValidationError):raise HTTPException(422,'请选择赋格导出的有效画布JSON文件；节点、连线或字段不符合要求') from None
        warnings=[];missing=set()
        with db() as con:
            for item in value.nodes:
                kept_video=[]
                for asset in item.video_assets:
                    try:
                        if resolve(asset.key,con)['kind']!='image':raise HTTPException(404)
                        kept_video.append(asset)
                    except HTTPException:warnings.append('视频参考素材不可用，未复制原素材')
                item.video_assets=kept_video
                kept_concat=[]
                for asset in item.concat_assets:
                    try:
                        if resolve(asset.key,con)['kind']!='video':raise HTTPException(404)
                        kept_concat.append(asset)
                    except HTTPException:warnings.append('拼接视频不可用，未复制原素材')
                item.concat_assets=kept_concat
                for shot in item.shots:
                    kept=[]
                    for asset in shot.assets:
                        try:
                            resolved=resolve(asset.key,con)
                            if resolved['kind']!=asset.kind:raise HTTPException(404)
                            kept.append(asset)
                        except HTTPException:warnings.append('分镜关联素材不可用，未复制原素材')
                    shot.assets=kept
                if not item.resource:continue
                try:
                    asset=resolve(item.resource,con)
                    if asset['kind']!={'image_generator':'image','video_generator':'video','video_concat':'video'}.get(item.kind,item.kind):raise HTTPException(404)
                except HTTPException:
                    warnings.append('节点“'+item.id+'”的素材不可用，未复制原素材')
                    item.resource=None
                    if item.kind not in ('image_generator','video_generator','video_concat'):
                        missing.add(item.id);item.kind='note';item.text=('素材占位：原媒体未包含在导出文件内。\n'+item.text)[:6000]
            value.edges=[edge for edge in value.edges if edge.source not in missing and edge.target not in missing]
            for item in value.nodes:
                if item.kind=='video_concat':
                    valid={'node:'+e.source for e in value.edges if e.target==item.id}|{'asset:'+a.key for a in item.concat_assets}
                    item.concat_order=[k for k in item.concat_order if k in valid]
            cid=uuid.uuid4().hex;now=time.time()
            con.execute('INSERT INTO studio_canvases VALUES(?,?,?,?,?,?,?)',(cid,uid(),title.strip() or '导入的画境',json.dumps(value.model_dump(),ensure_ascii=False),0,now,now))
        return {'id':cid,'version':0,'warnings':warnings}

    @router.get('/canvases/{cid}/share')
    def share_status(cid:str):
        with db() as con:
            canvas(cid,con);row=con.execute('SELECT id,expires,created,include_media FROM studio_canvas_shares WHERE canvas_id=? AND user_id=? AND revoked=0 AND expires>? ORDER BY created DESC LIMIT 1',(cid,uid(),time.time())).fetchone()
            return {'active':bool(row),'share':dict(row) if row else None}

    @router.post('/canvases/{cid}/share',status_code=201)
    def create_share(cid:str,body:ShareRequest):
        with db() as con:
            con.execute('BEGIN IMMEDIATE');row=canvas(cid,con)
            if row['version']!=body.version:raise HTTPException(409,'画布已更新，请保存后重新分享')
            sid=uuid.uuid4().hex;token=secrets.token_urlsafe(32);now=time.time();expires=now+body.days*86400
            con.execute('UPDATE studio_canvas_shares SET revoked=1 WHERE canvas_id=? AND user_id=?',(cid,uid()))
            con.execute('INSERT INTO studio_canvas_shares VALUES(?,?,?,?,?,?,?,?,?,?)',(sid,cid,uid(),hashlib.sha256(token.encode()).hexdigest(),row['document'],row['title'],expires,0,now,int(body.include_media)))
        # Fragment is never included in browser HTTP requests or referrers.
        return {'url':'/canvas-share.html#'+sid+'.'+token,'expires':expires,'read_only':True}

    @router.delete('/canvases/{cid}/share')
    def revoke_share(cid:str):
        with db() as con:
            canvas(cid,con);con.execute('UPDATE studio_canvas_shares SET revoked=1 WHERE canvas_id=? AND user_id=?',(cid,uid()))
        return {'ok':True}

def public_router(db,resolve):
    router=APIRouter(prefix='/api/v1/canvas-shares')
    def grant(sid,token,con):
        row=con.execute('''SELECT s.* FROM studio_canvas_shares s JOIN studio_canvases c
        ON c.id=s.canvas_id AND c.user_id=s.user_id WHERE s.id=? AND s.revoked=0 AND s.expires>?''',(sid,time.time())).fetchone()
        if not row or not token or len(token)>128 or not hmac.compare_digest(row['token_hash'],hashlib.sha256(token.encode()).hexdigest()):raise HTTPException(404,'分享链接无效、已过期或已撤销')
        return row

    @router.get('/{sid}')
    def read(sid:str,x_canvas_share:str|None=Header(default=None)):
        with db() as con:
            row=grant(sid,x_canvas_share,con);doc=json.loads(row['document'])
            for item in doc['nodes']:
                item['video_assets']=[]
                item['concat_assets']=[]
                item['concat_order']=[k for k in item.get('concat_order',[]) if k.startswith('node:')]
                for shot in item.get('shots',[]):shot['assets']=[]
                has_media=bool(item.pop('resource',None) and row['include_media'])
                item.pop('run_id',None)
                item.pop('director_choices',None);item.pop('director_state',None)
                if has_media:item['shared_media']='/api/v1/canvas-shares/'+sid+'/assets/'+item['id']
        return JSONResponse({'title':row['title'],'document':doc,'expires':row['expires'],'read_only':True},headers={'Cache-Control':'no-store','Referrer-Policy':'no-referrer'})

    @router.get('/{sid}/assets/{nid}')
    def media(sid:str,nid:str,x_canvas_share:str|None=Header(default=None)):
        with db() as con:
            row=grant(sid,x_canvas_share,con)
            if not row['include_media']:raise HTTPException(404,'分享未包含素材')
            item=next((n for n in json.loads(row['document'])['nodes'] if n['id']==nid and n.get('resource')),None)
            if not item:raise HTTPException(404,'分享中没有此素材')
            context=accounts.current_user.set({'id':row['user_id']})
            try:asset=resolve(item['resource'],con)
            finally:accounts.current_user.reset(context)
        return FileResponse(asset['path'],media_type=asset['mime'],headers={'Cache-Control':'private, no-store','Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff'})
    return router
