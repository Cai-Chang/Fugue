"""Resolve explicit @image keyframe instructions; never accept client role overrides."""
import re
from fastapi import HTTPException

MENTION=re.compile(r'@(图[1-9][0-9]?)(?![0-9])')
ROLES={'first':r'(?:首帧|第一帧|起始帧|开场画面|开场镜头|first\s+frame|start\s+frame)',
       'last':r'(?:尾帧|最后一帧|结束帧|结尾画面|结尾镜头|last\s+frame|end\s+frame)',
       'reference':r'(?:参考图|人物参考|角色参考|风格参考|reference\s+image)'}
CONNECT=r'\s*(?:(?:这张|该)?(?:图片|图像|画面))?\s*(?:(?:作为|用作|设为|设置为|指定为|当作|做为|为|是|充当|做|as)\s*)?(?:(?:整个|整段|本次|这个|这段|整部)?(?:视频|片段|影片)(?:的)?)?\s*'
REVERSE=r'\s*(?:(?:使用|采用|用|是|为|设为|设置为|取|选择|以|[:：])\s*)?'
NEGATION=re.compile(r'(?:不要|不用|无需|别|不使用|不采用|不把|不以)(?:再|使用|采用|把|将|以|用)?\s*$')

def infer_bindings(prompt,references):
    tags={r.tag for r in references};mentions=list(MENTION.finditer(prompt))
    missing={m.group(1) for m in mentions}-tags
    if missing:raise HTTPException(422,'描述引用了尚未上传或已移除的图片：'+','.join(sorted(missing)))
    used=set();assigned={tag:set() for tag in tags};unattached=set()
    for clause in re.split(r'[，,。；;\n！？!?]',prompt):
        local=list(MENTION.finditer(clause));negated=set()
        if not local:
            for role in ('first','last'):
                if re.search(ROLES[role],clause,re.I) and not re.search(r'不要|不用|无需|别',clause):unattached.add(role)
        for mention in local:
            if NEGATION.search(clause[max(0,mention.start()-14):mention.start()]):negated.add(mention.start())
            else:used.add(mention.group(1))
        for role,pattern in ROLES.items():
            matches=[]
            for match in re.finditer(r'(?P<tag>@图[1-9][0-9]?)(?![0-9])'+CONNECT+pattern,clause,re.I):matches.append((match,match.start('tag'),match.group('tag')[1:]))
            for match in re.finditer(pattern+REVERSE+r'(?P<tag>@图[1-9][0-9]?)(?![0-9])',clause,re.I):matches.append((match,match.start('tag'),match.group('tag')[1:]))
            resolved=False
            for match,start,tag in matches:
                if start in negated or NEGATION.search(clause[max(0,match.start()-14):match.start()]):continue
                assigned[tag].add(role);resolved=True
                # A grouped pair cannot silently turn into one keyframe plus one reference.
                if role!='reference' and re.search(r'@图[1-9][0-9]?\s*(?:和|与|、|及|以及)\s*$',clause[:start]):
                    raise HTTPException(422,'首帧或尾帧只能指定一张图片，请分别写明用途')
            if role!='reference' and re.search(pattern,clause,re.I) and local and not resolved:
                if not all(m.start() in negated for m in local):
                    raise HTTPException(422,'无法确定首尾帧绑定，请明确写成“@图1作为首帧”或“以@图2为尾帧”')
        # Natural endpoints without the literal word “frame”.
        for role,pattern in [('first',r'从\s*@(?P<tag>图[1-9][0-9]?)(?![0-9])\s*(?:的画面)?\s*开始'),('last',r'(?:以|用)\s*@(?P<tag>图[1-9][0-9]?)(?![0-9])\s*(?:的画面)?\s*(?:结束|收尾)')]:
            for match in re.finditer(pattern,clause):
                if not NEGATION.search(clause[max(0,match.start()-14):match.start()]):assigned[match.group('tag')].add(role)
    if used and any(not any(role in roles for roles in assigned.values()) for role in unattached):
        raise HTTPException(422,'首尾帧说明没有对应图片，请明确写成“@图1作为首帧”或“以@图2为尾帧”')
    bindings=[]
    for ref in references:
        if ref.tag not in used:continue
        roles=assigned[ref.tag]
        if len(roles)>1:raise HTTPException(422,ref.tag+'被指定了冲突用途，请为这张图片保留一种用途')
        bindings.append({'asset_id':ref.asset_id,'tag':ref.tag,'role':next(iter(roles)) if roles else 'reference'})
    for role,label in [('first','首帧'),('last','尾帧')]:
        if sum(item['role']==role for item in bindings)>1:raise HTTPException(422,'描述指定了多张'+label+'图，请只保留一张')
    if sum(item['role']=='reference' for item in bindings)>6:raise HTTPException(422,'纯参考图最多6张')
    return bindings
