"""Validated, data-only whitebox scenes shared by the browser and Blender."""
import math,re
from typing import Literal
from pydantic import BaseModel,ConfigDict,Field,model_validator

class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
class Vec(Strict):
    x:float=Field(default=0,ge=-100,le=100)
    y:float=Field(default=0,ge=0,le=50)
    z:float=Field(default=0,ge=-100,le=100)
class Size(Strict):
    x:float=Field(default=1,ge=.1,le=40)
    y:float=Field(default=1,ge=.1,le=40)
    z:float=Field(default=1,ge=.1,le=40)
class Actor(Strict):
    id:str=Field(pattern=r'^[a-zA-Z0-9_-]{1,48}$')
    name:str=Field(min_length=1,max_length=60)
    kind:Literal['box','wall','door','tree','pond','person','cylinder']='box'
    position:Vec=Field(default_factory=Vec)
    size:Size=Field(default_factory=Size)
    yaw:float=Field(default=0,ge=-360,le=360)
    action:Literal['stand','walk','turn']='stand'
    path:list[Vec]=Field(default_factory=list,max_length=12)
class Camera(Strict):
    path:list[Vec]=Field(default_factory=lambda:[Vec(x=8,y=5,z=10),Vec(x=5,y=3,z=8)],min_length=1,max_length=12)
    targets:list[Vec]=Field(default_factory=lambda:[Vec(y=1),Vec(y=1)],min_length=1,max_length=12)
    fov:float=Field(default=45,ge=20,le=90)
class Scene(Strict):
    title:str=Field(default='空间预演',min_length=1,max_length=80)
    duration:int=Field(default=5,ge=2,le=20)
    fps:Literal[12,24]=24
    resolution:Literal['480P','720P']='720P'
    ratio:Literal['16:9','9:16','1:1']='16:9'
    objects:list[Actor]=Field(default_factory=list,max_length=32)
    camera:Camera=Field(default_factory=Camera)
    @model_validator(mode='after')
    def unique(self):
        if len({o.id for o in self.objects})!=len(self.objects):raise ValueError('物件编号重复')
        return self

def interpolate(points,u):
    if len(points)==1:return points[0].model_dump()
    v=max(0,min(1,u))*(len(points)-1);i=min(len(points)-2,int(v));f=v-i
    return {k:getattr(points[i],k)*(1-f)+getattr(points[i+1],k)*f for k in ('x','y','z')}

def parts(kind):
    """Local Y-up geometry; all consumers use exactly these dimensions/pivots."""
    def p(shape,size,at,tag='',joint=None):return dict(shape=shape,size=size,at=at,tag=tag,joint=joint)
    if kind=='person':
        bones=[]
        def bone(tag,parent,pivot,shape,offset):
            bones.append(dict(p('sphere',shape,offset,tag,pivot),parent=parent))
        bone('hips','',[0,.93,0],[.165,.128,.115],[0,0,0])
        bone('chest','hips',[0,.16,0],[.202,.267,.127],[0,.13,0])
        bone('neck','chest',[0,.34,0],[.065,.102,.065],[0,.05,0])
        bone('head','neck',[0,.18,0],[.105,.143,.118],[0,0,0])
        bone('nose','head',[0,-.018,.112],[.023,.032,.037],[0,0,0])
        bone('chin','head',[0,-.079,.044],[.078,.065,.075],[0,0,0])
        for side,x in [('R',1),('L',-1)]:
            bone('eye'+side,'head',[.04*x,.02,.106],[.021,.012,.012],[0,0,0])
            bone('ear'+side,'head',[.104*x,0,0],[.018,.036,.021],[0,0,0])
            bone('arm'+side,'chest',[.218*x,.285,0],[.061,.176,.063],[0,-.14,0])
            bone('elbow'+side,'arm'+side,[0,-.29,0],[.049,.155,.05],[0,-.128,0])
            bone('hand'+side,'elbow'+side,[0,-.26,0],[.042,.088,.043],[0,-.045,0])
            bone('leg'+side,'hips',[.094*x,-.03,0],[.084,.235,.09],[0,-.202,0])
            bone('knee'+side,'leg'+side,[0,-.411,0],[.065,.224,.068],[0,-.202,0])
            bone('foot'+side,'knee'+side,[0,-.404,0],[.068,.061,.138],[0,-.022,.056])
        return bones
    if kind=='door':return [p('box',[.18,2.8,.3],[-1.1,1.4,0]),p('box',[.18,2.8,.3],[1.1,1.4,0]),p('box',[2.4,.25,.3],[0,2.8,0])]
    if kind=='tree':return [p('cylinder',[.22,2,.22],[0,1,0]),p('sphere',[1.1,1.1,1.1],[0,2.5,0])]
    return [p('cylinder' if kind=='cylinder' else 'box',[1,1,1],[0,.5,0])]

def pose(actor,u,duration):
    at=interpolate(actor.path,u) if actor.path else actor.position.model_dump();yaw=math.radians(actor.yaw)
    if actor.path and len(actor.path)>1:
        a=interpolate(actor.path,max(0,u-.001));b=interpolate(actor.path,min(1,u+.001))
        if abs(b['x']-a['x'])+abs(b['z']-a['z'])>.00001:yaw+=math.atan2(b['x']-a['x'],b['z']-a['z'])
    if actor.action=='turn':yaw+=u*math.pi
    swing=math.sin(u*duration*7)*.45 if actor.action=='walk' else 0
    return at,yaw,swing

def procedural(prompt):
    objects=[]
    def add(kind,name,pos,size=(1,1,1),**kw):objects.append(Actor(id='obj'+str(len(objects)+1),name=name,kind=kind,position=Vec(x=pos[0],y=pos[1],z=pos[2]),size=Size(x=size[0],y=size[1],z=size[2]),**kw))
    if any(k in prompt for k in ['墙','庭院','园林','房间','门']):
        add('wall','左侧墙体',(-4,0,0),(.25,3,8));add('wall','背景墙',(0,0,-4),(8,3,.25));add('door','门洞',(0,0,-3.7))
    if any(k in prompt for k in ['池','水','园林']):add('pond','池塘占位',(2,0,0),(3,.12,3))
    if any(k in prompt for k in ['树','森林','园林','庭院']):
        add('tree','树木占位',(-2.5,0,-1));add('tree','树木占位2',(3,0,-3))
    action='walk' if any(k in prompt for k in ['走','行走','跑','移动']) else 'turn' if '转身' in prompt else 'stand'
    add('person','人物占位',(0,0,-2.5),action=action,path=[Vec(z=-2.5),Vec(z=1.5)] if action=='walk' else [])
    if not objects: add('box','物体占位',(0,0,0))
    duration=re.search(r'(\d+)\s*秒',prompt)
    camera=Camera()
    if any(k in prompt for k in ['固定镜头','镜头固定']):camera.path=camera.path[:1]
    if any(k in prompt for k in ['环绕','绕拍']):camera.path=[Vec(x=8,y=4,z=8),Vec(x=-8,y=4,z=8)]
    if '俯拍' in prompt:camera.path=[Vec(x=1,y=12,z=3),Vec(x=1,y=10,z=2)]
    return Scene(objects=objects,camera=camera,duration=max(2,min(20,int(duration[1]))) if duration else 5)
