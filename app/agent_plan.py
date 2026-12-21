"""Validated creative briefs. Model output is data, never executable code."""
import base64
import io
import json
from pathlib import Path
from typing import Literal

from fastapi import HTTPException
from PIL import Image, ImageOps
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import lyrics_agent

class Spec(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)

class Shot(Spec):
    prompt: str = Field(min_length=1, max_length=1400)
    dialogue: str = Field(default='', max_length=120)
    duration: int = Field(default=5, ge=5, le=15)

class Script(Spec):
    title: str = Field(min_length=1, max_length=72)
    concept: str = Field(min_length=1, max_length=600)
    style: str = Field(min_length=1, max_length=500)
    subject: str = Field(min_length=1, max_length=600)
    images: list[str] = Field(max_length=3)
    shots: list[Shot] = Field(max_length=6)

class Options(Spec):
    mode: Literal['commerce','film','canvas']
    ratio: Literal['16:9','9:16','1:1','3:4','4:3'] = '16:9'
    resolution: Literal['480P','768P'] = '768P'
    reference: str | None = Field(default=None, pattern='^[a-f0-9]{32}$')
    voice: Literal['off','zh-huayan','en-lessac'] = 'off'
    music: str = Field(default='auto', pattern='^(auto|off|[a-f0-9-]{16,64})$')
    captions: bool = True
    seed: int = Field(default=42, ge=0, le=2147483647)

class Brief(Options):
    request: str = Field(min_length=1, max_length=1400)
    count: int = Field(default=3, ge=1, le=6)
    provider: Literal['template','cloud','local'] = 'template'
    previous: str | None = Field(default=None, pattern='^[a-f0-9]{32}$')
    vision: bool = False

class Plan(Options, Script):
    pass

def reference(con, user, aid):
    row = con.execute('''SELECT path FROM video_assets WHERE id=? AND user_id=?
        AND id NOT IN (SELECT id FROM video_removed_assets)''',(aid,user)).fetchone()
    if not row or not Path(row['path']).is_file():
        raise HTTPException(404,'参考图已移除或不可用，请重新上传')
    return row['path']

def inspect(path, vision):
    if not path:
        return '', None
    with Image.open(path) as source:
        size = source.size
        source.thumbnail((640,640))
        image = ImageOps.exif_transpose(source).convert('RGB')
        palette = image.quantize(colors=3).getpalette()[:9]
        colors = '、'.join('#'+bytes(palette[i:i+3]).hex() for i in range(0,len(palette),3))
        summary = f'参考图 {size[0]} × {size[1]}，画面主色 {colors}。'
        if not vision:
            return summary, None
        out = io.BytesIO()
        image.save(out, format='JPEG',quality=84)
        return summary, 'data:image/jpeg;base64,'+base64.b64encode(out.getvalue()).decode()

IMAGE_LABELS = {'commerce':['商品主图','场景海报','细节展示'],'film':['角色定妆'],'canvas':['画面设计']}

def check(plan):
    if len(plan.images)!=len(IMAGE_LABELS[plan.mode]) or any(not 1<=len(x.strip())<=1400 for x in plan.images):
        raise HTTPException(422,'请按方案补齐图片提示词，每条不超过 1400 字')
    if plan.mode=='canvas' and plan.shots:
        raise HTTPException(422,'画面设计不接受视频镜头')
    if not plan.shots and plan.mode!='canvas':
        raise HTTPException(422,'至少需要一个镜头')
    return plan

def template(b, prior):
    topic = b.request
    if prior:
        topic = prior['subject'][:260]+'。新要求 '+topic
    shop = b.mode=='commerce'
    subject = topic[:600]
    style = '柔和侧光，真实材质，商业静物摄影，统一色温与商品比例' if shop else '电影质感，自然柔光，固定主体的面容、衣着、场景和光向'
    images = ['纯白背景，商品完整居中，边缘清晰，无文案','生活场景中的商品，右侧留出标题空间','微距呈现商品表面材质与真实结构'] if shop else ['建立主体与环境的标准参考图，清晰正面，轮廓完整，无文字']
    beats = ['全景交代环境，缓慢靠近主体','中景跟随主体动作','侧面平移展示细节','特写捕捉光影变化','回到中景，主体完成动作','镜头缓缓拉远，定格收尾']
    if shop:
        beats = ['推近商品全貌，清晰展示外形','斜侧光扫过材质表面','展示使用场景','环绕展示边缘细节','回到商品正面','商品居中定格，留出品牌空间']
    if len(topic)>600:
        # Keep the rest of the brief in the generation prompts, not just in history.
        images = [f'{text}。{topic[600:]}' for text in images]
    lines = [s.strip() for s in topic.replace('\n','。').split('。') if s.strip()]
    shots = []
    for i in range(b.count if b.mode!='canvas' else 0):
        idx = 5 if i==b.count-1 and i else i
        line = lines[i] if i<len(lines) else ''
        shots.append(Shot(prompt=beats[idx]+('。'+line[:900] if line else ''),
                          dialogue=line if len(line)<=22 else ''))
    return Script(title=topic[:32],concept=('突出商品轮廓、材质和使用场景，不虚构卖点。' if shop else '以统一参考图建立视觉基调，按景别推进。')+topic[:350],
                  subject=subject,style=style,images=images,shots=shots)

async def compose(root, user, b, prior, path):
    if b.vision and (b.provider!='local' or not path):
        raise HTTPException(422,'图片识别需要参考图和支持视觉的本地模型')
    summary, url = inspect(path,b.vision)
    options = b.model_dump(include=set(Options.model_fields))
    if b.provider=='template':
        script = template(b,prior)
        model = '本地规则模板'
    else:
        config = lyrics_agent.read_settings(root,user) | {'mode':b.provider}
        count = b.count if b.mode!='canvas' else 0
        system = ('你是中文创意导演。仅返回 JSON 对象，字段为 title(短标题), concept(创意方案或商品卖点文案), '
                  'subject(固定人物外观或商品特征), style(画风与光线), images(提示词字符串数组), '
                  'shots(对象数组，每项只有 prompt 画面与运镜、dialogue 简短旁白、duration 5到15的整数秒)。'
                  '不要写 @图 编号。只使用用户给出的事实，未见图片禁止推断图中内容，不虚构商品参数。'
                  '有图时识别主体与外观，在方案中总结。续改时保留未要求变更的设定。'
                  f'图片按顺序生成 {IMAGE_LABELS[b.mode]}，镜头严格 {count} 个。')
        content = json.dumps(dict(需求=b.request,上版=prior,图像信息=summary,画幅=b.ratio),ensure_ascii=False)
        if url:
            content = [{'type':'text','text':content},{'type':'image_url','image_url':{'url':url}}]
        raw, meta = await lyrics_agent.provider.complete(config,[{'role':'system','content':system},{'role':'user','content':content}])
        try:
            script = Script.model_validate(raw)
            if len(script.shots)!=count:
                raise ValueError()
        except (ValidationError,ValueError):
            raise HTTPException(502,'模型返回的镜头数或方案格式不正确，请调整需求后重试') from None
        model = meta['model']
    plan = check(Plan(**options,**script.model_dump()))
    return plan, summary, model

def steps(p):
    items = {f'image{i}':name for i,name in enumerate(IMAGE_LABELS[p.mode])}
    if p.mode=='commerce':
        items['detail']='详情长图'
    items.update({f'shot{i}':f'镜头 {i+1}' for i in range(len(p.shots))})
    if p.shots:
        items['finish']='剪辑成片'
    return items

def dependencies(p,key):
    if key=='finish':
        return [f'shot{i}' for i in range(len(p.shots))]
    if key=='detail':
        return ['image0','image1','image2']
    if key!='image0' and not p.reference:
        return ['image0']
    return []

def graph(p, outputs):
    from .studio_workspace import CanvasDocument
    nodes, edges = [], []
    def node(id,kind,x,y,width,**opts):
        nodes.append(dict(id=id,kind=kind,x=x,y=y,width=width,**opts))
    def link(a,b,**opts):
        edges.append(dict(id=f'e{len(edges)}',source=a,target=b,**opts))
    node('subject','note',0,0,310,text=p.subject)
    node('style','style',0,320,310,text=p.style)
    if p.reference:
        node('ref','image',0,780,310,resource='reference:'+p.reference)
    for i,prompt in enumerate(p.images):
        key = f'image{i}'
        node(key,'image_generator',420,i*900,410,text=prompt,
             settings=dict(model='minimax-h3-image',ratio='1:1' if p.mode=='commerce' else p.ratio,resolution='1080P',seed=p.seed))
        for parent in ['subject','style']+(['ref'] if p.reference else ['image0'] if i else []):
            link(parent,key)
    if p.shots:
        node('board','storyboard',980,0,1020,height=760,text=p.concept,
             shots=[dict(id=f's{i}',**s.model_dump()) for i,s in enumerate(p.shots)],active_shot_id='s0')
        for src in ['subject','style','ref' if p.reference else 'image0']:
            link(src,'board')
        if len(p.shots)>1:
            node('merge','video_concat',2760,0,520,concat_order=['node:shot'+str(i) for i in range(len(p.shots))])
        for i,s in enumerate(p.shots):
            key=f'shot{i}'
            node(key,'video_generator',2150,i*730,470,video_settings=dict(ratio=p.ratio,resolution=p.resolution,duration=s.duration,seed=p.seed))
            link('board',key,source_shot_id=f's{i}')
            link('subject',key)
            if len(p.shots)>1:
                link(key,'merge')
    for item in nodes:
        if item['id'] in outputs:
            item['resource']='generated:'+outputs[item['id']]
    if 'detail' in outputs:
        node('detail','image',980,920,380,resource='generated:'+outputs['detail'])
    if 'finish' in outputs:
        node('finish','video',2770,940,540,resource='generated:'+outputs['finish'])
    return CanvasDocument(nodes=nodes,edges=edges,pan_x=60,pan_y=110,zoom=.36)
