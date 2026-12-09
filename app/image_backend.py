"""Image model capabilities and deterministic @image-to-asset bindings."""
import os,re
from pathlib import Path
from fastapi import HTTPException

MODELS={'qwen-image':'Qwen Image · 2512 / Edit 2511','minimax-h3-image':'MiniMax H3 Image · BF16'}
RATIOS=['21:9','16:9','4:3','1:1','3:4','9:16']
MODEL_RESOLUTIONS={'qwen-image':['480P','720P','1080P','2K'],'minimax-h3-image':['1080P','2K','4K']}
# Old snapshots retain their original dimensions when regenerated.
RESOLUTIONS=['480P','720P','768P','1080P','2K','4K']
MENTION=re.compile(r'@(图[1-9][0-9]?)(?![0-9])')

def config_path():return Path(os.environ.get('FUGUE_IMAGE_CONFIG','/nonexistent/fugue-images.json'))
def configured():return config_path().is_file()
def default_resolution(model):return '720P' if model=='qwen-image' else '1080P'
def models():return [{'id':key,'name':name,'kind':'image','ready':configured(),'ratios':RATIOS,'resolutions':MODEL_RESOLUTIONS[key],'default_resolution':'720P' if key=='qwen-image' else '1080P','canvas_sizes':{resolution:{ratio:dimensions(ratio,resolution,key) for ratio in RATIOS} for resolution in MODEL_RESOLUTIONS[key]},'reference_limit':8} for key,name in MODELS.items()]

def dimensions(ratio,resolution,model=None):
    if ratio not in RATIOS or resolution not in RESOLUTIONS:raise HTTPException(422,'图片模型不支持此画幅或清晰度')
    if model is not None and resolution not in MODEL_RESOLUTIONS.get(model,[]):raise HTTPException(422,'所选图片模型不支持此清晰度')
    width,height=map(int,ratio.split(':'))
    if resolution=='2K':scale=(2048 if width==height else 2560)/max(width,height)
    elif resolution=='4K':scale=4096/max(width,height)
    else:scale=int(resolution[:-1])/min(width,height)
    alignment=16 if model=='qwen-image' else 32
    return max(alignment,round(width*scale/alignment)*alignment),max(alignment,round(height*scale/alignment)*alignment)

def prepare(body,lookup):
    if body.model not in MODELS:raise HTTPException(422,'请选择图片模型')
    if 'resolution' not in body.model_fields_set:body=body.model_copy(update={'resolution':default_resolution(body.model)})
    if not body.prompt.strip():raise HTTPException(422,'请输入图片描述')
    width,height=dimensions(body.ratio,body.resolution,body.model)
    tags=[ref.tag for ref in body.references]
    if len(tags)!=len(set(tags)) or len({ref.asset_id for ref in body.references})!=len(tags):raise HTTPException(422,'参考图或引用名称重复')
    mentioned={match.group(1) for match in MENTION.finditer(body.prompt)}
    missing=mentioned-set(tags)
    if missing:raise HTTPException(422,'描述引用了尚未上传或已移除的图片：'+','.join(sorted(missing)))
    if body.references and not mentioned:raise HTTPException(422,'请在描述中使用 @图N 指定参考图片，或移除图片后进行文生图')
    # Validate every submitted asset, including unused ones. No directory scan.
    paths={ref.tag:lookup(ref.asset_id) for ref in body.references}
    refs=[{'asset_id':ref.asset_id,'tag':ref.tag,'role':'reference'} for ref in body.references if ref.tag in mentioned]
    labels={ref['tag']:(f'<Picture {i}>' if body.model=='minimax-h3-image' else f'图片{i}') for i,ref in enumerate(refs,1)}
    value=body.model_dump();value.update(kind='image',references=refs,compiled_prompt=MENTION.sub(lambda match:labels[match.group(1)],body.prompt),reference_paths=[paths[ref['tag']] for ref in refs],first=None,last=None,width=width,height=height)
    value['engine']='local-qwen-image-edit-2511' if refs else 'local-qwen-image-2512'
    if body.model=='minimax-h3-image':value['engine']='minimax-h3-image'
    return value
