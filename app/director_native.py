"""Fixed-schema native Director plans. No client supplied Comfy graphs or paths."""
import copy, hashlib, json, math, re,os
from pathlib import Path
from fastapi import HTTPException

CATALOG=Path(__file__).with_name('static')/'director-native'/'catalog.json'
ADDONS={'semantic_bridge':'SemanticBridge','selflift':'SelfLift','refine':'Refine','face_refine':'FaceRefine','vsr':'RelayVSR'}
MEDIA_KEYS={'imageFile','image_file','videoFile','video_file','audioFile','audio_file','fileName','filename','previewImageFile','preview_image_file','pairedAudioFile','paired_audio_file'}

def namespace(user,cid,nid):
    return 'fugue_'+hashlib.sha256((user+':'+cid+':'+nid).encode()).hexdigest()[:32]

def schemas():
    config=Path(os.environ.get('FUGUE_DIRECTOR_CONFIG','/data/bld/director/config.json'))
    path=Path(json.loads(config.read_text()).get('catalog',str(CATALOG))) if config.is_file() else CATALOG
    data=json.loads(path.read_text(encoding='utf-8'))
    allowed={'UNETLoader','UpscaleModelLoader','VAELoader','H3ReferenceModelLoader','CLIPLoader','BasicScheduler','ManualSigmas','CreateVideo','SaveVideo'}
    return {k:v for k,v in data.items() if k.startswith('MiniMaxH3Director') or k in allowed}

def primitive_fields(schema):
    return {k:v for group in ('required','optional') for k,v in schema['input'].get(group,{}).items() if isinstance(v[0],list) or v[0] in ('INT','FLOAT','BOOLEAN','STRING')}

def defaults(schema):
    return {k:(v[1]['default'] if len(v)>1 and 'default' in v[1] else v[0][0]) for k,v in primitive_fields(schema).items() if (len(v)>1 and 'default' in v[1]) or isinstance(v[0],list) and v[0]}

def choices(schema,key):
    spec=schema.get('input',{}).get('required',{}).get(key,[])
    if not spec:return []
    return spec[0] if isinstance(spec[0],list) else spec[1].get('options',[]) if len(spec)>1 else []

def validated_widgets(values,schema):
    out=defaults(schema);fields=primitive_fields(schema)
    for k,v in values.items():
        if k not in fields:raise HTTPException(422,'不支持的导演参数：'+k)
        spec=fields[k];t=spec[0];meta=spec[1] if len(spec)>1 else {}
        if isinstance(t,list):
            if v not in t:raise HTTPException(422,'参数选项不存在：'+k)
        elif t=='BOOLEAN':
            if not isinstance(v,bool):raise HTTPException(422,'开关参数无效：'+k)
        elif t in ('INT','FLOAT'):
            if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or t=='INT' and int(v)!=v or v<meta.get('min',-1e30) or v>meta.get('max',1e30):raise HTTPException(422,'数值超出范围：'+k)
        elif not isinstance(v,str) or len(v)>500000:raise HTTPException(422,'文字参数无效：'+k)
        out[k]=v
    return out

def media_paths(value):
    if isinstance(value,dict):
        for k,v in value.items():
            if k in ('fileName','filename') and any(value.get(path) for path in MEDIA_KEYS-{'fileName','filename'}):continue
            if k in MEDIA_KEYS and isinstance(v,str) and v and not v.startswith(('blob:','data:')):yield v,value
            elif isinstance(v,(dict,list)):yield from media_paths(v)
    elif isinstance(value,list):
        for v in value:yield from media_paths(v)

def validate_state(state):
    if not isinstance(state,dict) or len(json.dumps(state,ensure_ascii=False))>650000:raise HTTPException(422,'导演台数据过大')
    catalog=schemas();w=validated_widgets(state.get('widgets',{}),catalog['MiniMaxH3Director'])
    try:timeline=json.loads(w.get('timeline_data') or '{}')
    except (ValueError,TypeError):raise HTTPException(422,'导演时间轴 JSON 无效')
    if not isinstance(timeline,dict):raise HTTPException(422,'导演时间轴必须是对象')
    # Upstream uses typed media descriptors; hidden absolute paths and remote URLs are forbidden.
    for path,owner in media_paths(timeline):
        if '\\' in path or path.startswith(('/','http:','https:')) or '..' in Path(path).parts or owner.get('type','input')!='input':raise HTTPException(422,'参考素材必须来自本账号的导演素材库')
    groups=timeline.get('segments',[])
    if not isinstance(groups,list) or len(groups)>100:raise HTTPException(422,'单台最多100个时间轴片段')
    if not 1<=w['frame_rate']<=60:raise HTTPException(422,'当前平台支持1—60帧/秒')
    if timeline.get('frameRate',w['frame_rate'])!=w['frame_rate']:raise HTTPException(422,'时间轴帧率与生成设置不一致')
    def bounded(value,minimum,maximum):return isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value) and minimum<=value<=maximum
    for group in groups:
        if not isinstance(group,dict):raise HTTPException(422,'片段格式无效')
        for key in ('length','frameCount'):
            if key in group and not bounded(group[key],1,w['frame_rate']*120):raise HTTPException(422,'每组最长120秒，请拆分片段')
        if 'durationSec' in group and not bounded(group['durationSec'],.2,120):raise HTTPException(422,'每组时长须为0.2—120秒')
        if 'start' in group and not bounded(group['start'],0,w['frame_rate']*12000):raise HTTPException(422,'片段起点超出范围')
    output=timeline.get('output',{})
    if not isinstance(output,dict):raise HTTPException(422,'输出设置无效')
    for key in ('width','height','longEdge'):
        if key in output and not bounded(output[key],0,4096):raise HTTPException(422,'当前平台输出边长最高4096像素')
    for key in ('width','height'):
        if not 256<=w[key]<=4096 or w[key]%32:raise HTTPException(422,'宽高须为256—4096之间32的倍数')
    if w['width']*w['height']>4096*2160:raise HTTPException(422,'生成画幅过大')
    addons={}
    for key,config in state.get('addons',{}).items():
        if key not in ADDONS or not isinstance(config,dict):raise HTTPException(422,'未知导演组件')
        schema=catalog['MiniMaxH3Director'+ADDONS[key]];values=config.get('widgets',{})
        if not config.get('enabled'):
            fields=primitive_fields(schema);values={k:v for k,v in values.items() if k in fields and (not isinstance(fields[k][0],list) or v in fields[k][0])}
        addons[key]={'enabled':bool(config.get('enabled')), 'widgets':validated_widgets(values,schema)}
        if config.get('sampling'):
            s=config['sampling'];steps=s.get('steps',20);denoise=s.get('denoise',.35);scheduler=s.get('scheduler','simple')
            if not isinstance(steps,int) or not 1<=steps<=1000 or not isinstance(denoise,(int,float)) or not 0<=denoise<=1 or scheduler not in ('simple','normal','karras','exponential','sgm_uniform','ddim_uniform','beta','linear_quadratic','kl_optimal'):raise HTTPException(422,'二采调度参数无效')
            addons[key]['sampling']={'steps':steps,'denoise':denoise,'scheduler':scheduler}
    links={};menus={'refine_model':('UNETLoader','unet_name'),'hires_model':('UNETLoader','unet_name'),'upscale_model':('UpscaleModelLoader','model_name'),'vsr_model':('UNETLoader','unet_name'),'vsr_vae':('VAELoader','vae_name')}
    for key,value in state.get('links',{}).items():
        if not value:continue
        if key in menus:
            klass,field=menus[key]
            if value not in choices(catalog.get(klass,{}),field):raise HTTPException(422,'附加模型不可用：'+key)
        elif key in ('sigmas','refine_sigmas','face_sigmas'):
            if not isinstance(value,str) or len(value)>4000:raise HTTPException(422,'噪声表过长')
            try:nums=[float(s.strip()) for s in value.split(',')]
            except ValueError:raise HTTPException(422,'噪声表须为逗号分隔的数字')
            if not 2<=len(nums)<=512 or any(not math.isfinite(x) or not 0<=x<=1000 for x in nums) or any(a<b for a,b in zip(nums,nums[1:])):raise HTTPException(422,'噪声表须为降序的非负数字')
        else:raise HTTPException(422,'不支持的附加输入')
        links[key]=value
    return {'widgets':w,'addons':addons,**({'links':links} if links else {})}

def build_graph(workflows,catalog,state,prefix,cache,resources=None):
    def groups(klass):return {k:v[1]['default'] for k,v in catalog[klass]['input'].get('required',{}).items() if v[0]=='BDGROUP' and len(v)>1 and 'default' in v[1]}
    w={**groups('MiniMaxH3Director'),**copy.deepcopy(state['widgets'])};task=w['task_type'].split(' ')[0]
    def tags(text):
        for pattern,kind in [(r'@(?:图片|图|Image)\s*([1-9])(?!\d)','Picture'),(r'@(?:视频|Video)\s*([1-3])(?!\d)','Video'),(r'@(?:音频|Audio)\s*([1-3])(?!\d)','Audio')]:text=re.sub(pattern,lambda m:'<'+kind+' '+m[1]+'>',text,flags=re.I)
        return text
    timeline=json.loads(w.get('timeline_data') or '{}')
    def normalize(value):
        if isinstance(value,dict):
            for key,item in value.items():
                if key=='prompt' and isinstance(item,str):value[key]=tags(item)
                elif isinstance(item,(dict,list)):normalize(item)
        elif isinstance(value,list):
            for item in value:normalize(item)
    normalize(timeline);w['timeline_data']=json.dumps(timeline,ensure_ascii=False);w['global_prompt']=tags(w.get('global_prompt',''))
    base=json.loads((Path(workflows)/('reference.json' if task in ('r2v','v2v','rv2v','mixed') else 'start_end.json')).read_text())
    graph={k:base[k] for k in ('model','clip','video_vae','audio_vae')}
    links=state.get('links',{})
    for key in ('refine_model','hires_model','vsr_model'):
        if links.get(key):graph[key+'-loader']={'class_type':'UNETLoader','inputs':{'unet_name':links[key],'weight_dtype':'default'}}
    for key in ('sigmas','refine_sigmas','face_sigmas'):
        if links.get(key):graph[key+'-manual']={'class_type':'ManualSigmas','inputs':{'sigmas':links[key]}}
    for key in ('model','clip','video_vae','audio_vae'):w[key]=[key,0]
    if links.get('sigmas'):w['sigmas']=['sigmas-manual',0]
    w['cache_name']=cache
    for key,suffix in ADDONS.items():
        config=state.get('addons',{}).get(key,{})
        if not config.get('enabled'):continue
        klass='MiniMaxH3Director'+suffix;inputs={**groups(klass),**copy.deepcopy(config['widgets'])}
        # These are real upstream node links; no reimplementation of their algorithms.
        if key=='refine' and inputs.get('mode')!='latent_upscale':
            sampling=config.get('sampling',{'scheduler':'simple','steps':20,'denoise':.35})
            graph['refine_sigmas']={'class_type':'BasicScheduler','inputs':{'model':['model',0],**sampling}}
            inputs['sigmas']=['refine_sigmas',0];inputs['refine_model']=['model',0]
            if links.get('refine_sigmas'):inputs['sigmas']=['refine_sigmas-manual',0]
            if links.get('refine_model'):inputs['refine_model']=['refine_model-loader',0]
            if links.get('upscale_model'):
                graph['upscale-loader']={'class_type':'UpscaleModelLoader','inputs':{'model_name':links['upscale_model']}};inputs['upscale_model']=['upscale-loader',0]
        if key=='selflift':inputs['model_hires']=['model',0]
        if key=='selflift' and links.get('hires_model'):inputs['model_hires']=['hires_model-loader',0]
        if key=='face_refine' and links.get('face_sigmas'):inputs['sigmas']=['face_sigmas-manual',0]
        if key=='vsr':
            resources=resources or {}
            resources={**resources,**({'relay_model':links['vsr_model']} if links.get('vsr_model') else {}),**({'relay_vae':links['vsr_vae']} if links.get('vsr_vae') else {})}
            if not resources.get('relay_model') or not resources.get('relay_vae'):raise RuntimeError('RelayVSR 独立模型和 VAE 尚未配置')
            graph['relay_model']={'class_type':'UNETLoader','inputs':{'unet_name':resources['relay_model'],'weight_dtype':'default'}}
            graph['relay_vae']={'class_type':'VAELoader','inputs':{'vae_name':resources['relay_vae']}}
            inputs.update(model=['relay_model',0],vae=['relay_vae',0])
        graph[key]={'class_type':klass,'inputs':inputs};w[key]=[key,0]
    graph['1']={'class_type':'MiniMaxH3Director','inputs':w}
    graph['video']={'class_type':'CreateVideo','inputs':{'images':['1',0],'audio':['1',1],'fps':['1',2]}}
    graph['92']={'class_type':'SaveVideo','inputs':{'video':['video',0],'filename_prefix':prefix,'format':'auto','codec':'auto'}}
    timeline=json.loads(state['widgets'].get('timeline_data') or '{}')
    segments=timeline.get('output',{}).get('exportMode')=='segments'
    graph['delivery']={'class_type':'FugueDirectorDelivery','inputs':{'report':['1',5],'prefix':prefix,'merge':segments}}
    if segments:graph.pop('92');graph.pop('video');graph['92']=graph.pop('delivery')
    for name,slot,flag in [('source',4,state['widgets'].get('export_source_images')),('first-pass',6,state.get('addons',{}).get('refine',{}).get('enabled')),('pre-face',7,state['widgets'].get('export_pre_face_refine'))]:
        if not flag:continue
        graph[name+'-video']={'class_type':'CreateVideo','inputs':{'images':['1',slot],'audio':['1',1],'fps':['1',2]}}
        graph[name+'-save']={'class_type':'SaveVideo','inputs':{'video':[name+'-video',0],'filename_prefix':prefix+'/'+name,'format':'auto','codec':'auto'}}
    return graph
