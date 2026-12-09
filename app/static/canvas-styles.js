/* Original, model-independent style recipes. Illustrations are visual guides. */
window.CanvasStyles=(()=>{
  const groups=['全部','电影写实','动漫插画','东方美学','三维设计','商业视觉','艺术实验'];
  const rows=[
    ['cinema','电影写实','日落叙事','GOLDEN HOUR','温暖、克制，适合校园与生活故事。',['暖金色','自然光','电影构图'],'电影感写实影像，日落时分的暖金色侧逆光，低饱和胶片色彩，真实材质，主体清晰，背景具有空间层次，中远景与适度景深，情绪温暖而克制，保留场景叙事细节。','校园、旅行、日常叙事','用光线和空间传达情绪，避免过度磨皮与过强光晕。'],
    ['noir','电影写实','雨夜悬疑','MIDNIGHT FRAME','冷调雨夜，用留白与阴影建立张力。',['冷青色','明暗反差','雨夜'],'写实悬疑电影风格，雨夜城市环境，冷青色环境光与少量暖色灯光形成对比，潮湿表面和真实反射，深色阴影，节制的画面信息，明确的视觉焦点与前中后景层次，紧张而安静，避免无关人物和过量霓虹。','悬疑、城市夜景、心理叙事','让少量灯光引导视线，不以暗到看不清替代氛围。'],
    ['portrait','电影写实','生活肖像','QUIET PORTRAIT','自然窗光，呈现人物细微的情绪。',['窗光','真实肤质','柔和背景'],'自然人像摄影风格，柔和窗光，真实皮肤纹理和衣料质感，准确的人体比例，安静的背景，细腻的面部表情，温和中性色调与适度景深，人物和环境关系可信，避免塑料肤质与夸张锐化。','人物定妆、生活短片、情绪肖像','人物身份、衣着与动作由文字节点定义，画风只约束视觉语言。'],
    ['anime','动漫插画','晴空物语','BLUE DAY','干净线稿与通透光影，轻盈明亮。',['日系动画','清晰线稿','晴空'],'日系二维动画风格，清晰而有轻重变化的线稿，细腻手绘背景，通透蓝天和自然光，柔和赛璐璐上色，协调的人物比例，画面明快，主体轮廓清楚，保留环境细节与景深层次，避免杂乱描边。','青春故事、校园、轻冒险','保持人物和背景的绘制语言一致。'],
    ['comic','动漫插画','都市漫格','CITY PANELS','有力度的线条与利落构图，适合漫剧。',['漫画','都市','图形构图'],'现代都市漫画风格，有节奏的清晰线条，简洁块面上色，准确透视，利落的角色轮廓和服装结构，适度网点与明暗对比，构图有叙事张力，不添加文字、对白气泡或分镜边框。','都市漫剧、动作、角色海报','单张画面保持一个主要动作，不强制生成多格漫画。'],
    ['storybook','动漫插画','林间童话','LITTLE WONDERS','柔软笔触，像翻开一本安静的绘本。',['绘本','纸张纹理','温暖'],'温暖的儿童绘本插画风格，手绘水粉与彩铅质感，柔和圆润的造型，细腻纸张颗粒，低饱和的暖色和森林绿，层叠的植物与空间，生动而克制的小细节，统一的角色比例，不添加文字。','童话、治愈故事、亲子内容','纹理服务于主体，避免密集细节干扰阅读。'],
    ['ink','东方美学','水墨留山','INK & SILENCE','墨色晕染与大片留白，呈现山水意境。',['水墨','留白','山水'],'东方水墨山水美学，宣纸肌理，浓淡有序的墨色晕染，简练笔触，山峦与水面形成疏密关系，大面积有意留白，远近层次通过墨色和雾气区分，少量朱红点缀，安静含蓄，不添加题字、印章或水印。','山水、诗意场景、东方故事','用墨色层次组织空间，保留主体和叙事情境。'],
    ['guofeng','东方美学','青绿入画','JADE LANDSCAPE','青绿设色与细线，构筑东方幻想。',['青绿','工笔','东方幻想'],'东方青绿山水与工笔插画风格，石青石绿为主色，细致线描，矿物颜料般的层叠色泽，流畅云气和山石结构，少量金色装饰，人物衣纹与场景细节协调，优雅庄重，不添加书法文字或边框。','东方幻想、古风、山水场景','服装时代与道具以主体描述为准，不混入无关历史元素。'],
    ['heritage','东方美学','古城烟火','OLD TOWN LIGHT','温润旧色与生活气息，捕捉古城的日常。',['古城','暖灰','生活感'],'东方古城纪实影像风格，温润的灰瓦与木石材质，朴素衣料和真实生活细节，柔和散射光，暖灰与土黄色调，空间透视准确，街巷具有纵深，气氛安静而有烟火气，不添加文字或不符场景的现代标识。','古城日常、文化故事、生活影像','场景地点和时代由文字输入明确，画风不擅自替换题材。'],
    ['clay','三维设计','软陶小世界','SOFT LITTLE WORLD','手作质感与柔和体积，轻松又有趣。',['软陶','圆润','柔光'],'精致软陶定格动画质感，柔和圆润的立体造型，细微手作压痕和哑光表面，温暖奶油色与低饱和配色，小型布景，柔和漫射光与接触阴影，简洁构图，物体体积明确，避免过亮塑料反射。','治愈短片、角色设计、趣味场景','保留主体形态，材质和比例保持协调。'],
    ['isometric','三维设计','微缩城景','MINIATURE CITY','俯瞰一方微缩世界，秩序清楚、细节丰富。',['等距视角','微缩','空间设计'],'精致三维微缩场景，等距轴测视角，统一透视和比例，建筑与物体造型简洁，边缘圆润，柔和环境光与清晰接触阴影，低饱和配色，场景层次和路径关系清楚，干净背景，不添加标注文字。','场景设定、城市概念、空间展示','视角尽量稳定，不同时混用多个透视系统。'],
    ['fantasy','三维设计','云上奇境','ABOVE THE CLOUDS','辽阔云海与奇幻体积，适合宏大场景。',['三维动画','云海','幻想'],'高品质三维动画电影美术风格，清晰的立体形态，辽阔空间与层叠云雾，柔和体积光，梦幻但协调的冷暖配色，主体轮廓突出，精致材质与适度细节，宏大而富有想象力，避免过度锐化。','幻想故事、冒险、世界观场景','环境可以宏大，主体仍需保持明确的视觉焦点。'],
    ['product','商业视觉','珍珠静物','PEARL OBJECTS','珍珠白与柔光，突出材质与呼吸感。',['珍珠白','静物','精致布光'],'高品质商业静物摄影，珍珠白与暖灰背景，精致柔光布光，主体材质真实，边缘高光克制，清晰接触阴影，干净的几何构图和充足留白，强调形态与表面细节，不添加品牌、标签或装饰文字。','产品展示、品牌视觉、静物','保留产品的真实结构，避免无关装饰覆盖关键细节。'],
    ['fashion','商业视觉','时尚光影','EDITORIAL LIGHT','雕塑般的布光，强调姿态与材质。',['时尚','雕塑光','高级灰'],'高级时尚杂志影像风格，简洁背景，有方向的柔硬结合布光，克制的高级灰与中性色，清晰人物姿态与服装剪裁，真实皮肤和面料质感，图形化构图，不添加杂志标题、品牌或水印。','时尚人像、角色造型、海报视觉','姿态自然，服装结构与人体比例准确。'],
    ['food','商业视觉','暖食日记','SLOW TABLE','自然食物色泽与桌面光，呈现日常温度。',['美食','木质','自然光'],'自然美食与生活方式摄影风格，柔和侧窗光，真实食物色泽与表面质感，暖色木质或亚麻桌面，简洁道具，清楚的主体与适度景深，画面干净舒适，避免过量饱和与不自然油光，不添加文字。','美食、生活方式、日常静物','道具与食物比例自然，主体仍以输入描述为准。'],
    ['watercolor','艺术实验','水彩微光','WASHED IN LIGHT','透明叠色与轻柔晕染，适合抒情画面。',['水彩','透明叠色','纸感'],'通透水彩插画风格，透明色层轻柔叠加，边缘自然晕染，保留纸白与手绘颗粒，温和冷暖配色，主体结构清晰，画面轻盈，避免过度写实与厚重描边，不添加文字。','抒情画面、旅行、音乐视觉','晕染不淹没主体轮廓，留白具有节奏。'],
    ['retro','艺术实验','旧日海报','PRINTED MEMORIES','复古配色与印刷颗粒，画面有鲜明节奏。',['复古','套色','印刷颗粒'],'复古丝网印刷海报视觉，有限色板，以奶油色、砖红和墨绿形成对比，大面积图形块面，清晰轮廓，适量套色偏移与纸张颗粒，构图大胆而平衡，不添加文字、数字或标志。','音乐封面、主题海报、概念插画','通过图形和色彩表达主题，不依赖生成文字。'],
    ['neon','艺术实验','霓虹未来','AFTER DARK','电光色彩与未来空间，营造夜行气氛。',['霓虹','未来都市','冷暖对照'],'未来都市概念视觉，深蓝与石墨色环境，少量电光青和珊瑚红霓虹，真实的金属与玻璃材质，空间具有纵深，局部反射与雾气增强层次，视觉焦点明确，不堆叠无意义标识，不添加可读文字。','科幻、夜景、音乐概念视觉','控制光源数量，避免霓虹遮蔽人物与环境结构。']
  ];
  const presets=rows.map(([id,group,name,english,description,tags,prompt,use,tip])=>({id,group,name,english,description,tags,prompt,use,tip,image:'/style-previews/'+id+'.svg'}));
  const find=text=>presets.find(p=>p.prompt===text);
  function open({current,onApply,onClose}){
    const {node}=FugueStudio;const dialog=node('dialog','style-atlas');dialog.setAttribute('aria-labelledby','styleAtlasTitle');
    let category='全部',query='',detail=null,returnFocus=document.activeElement;
    const head=node('header','style-atlas-head'),heading=node('div');heading.append(node('span','style-atlas-eyebrow','FUGUE / STYLE ATLAS'));const title=node('h2','','画风图鉴');title.id='styleAtlasTitle';heading.append(title,node('p','','为同一个故事，找到不同的视觉表达。'));
    const searchWrap=node('label','style-atlas-search'),search=node('input');search.type='search';search.placeholder='搜索画风、题材或质感';search.setAttribute('aria-label','搜索画风');searchWrap.append(node('span','','⌕'),search);
    const close=node('button','style-atlas-close','×');close.type='button';close.setAttribute('aria-label','关闭画风图鉴');close.onclick=()=>dialog.close();head.append(heading,searchWrap,close);
    const filters=node('nav','style-atlas-filters');filters.setAttribute('aria-label','画风分类');
    const content=node('div','style-atlas-content'),footer=node('footer','style-atlas-footer'),caption=node('span','','原创插画仅作风格示意；应用的是提示词，实际出图以模型为准。');footer.append(caption);dialog.append(head,filters,content,footer);
    function button(label,cls,action){const b=node('button',cls,label);b.type='button';b.onclick=action;return b}
    function chips(){filters.replaceChildren();groups.forEach(g=>{const b=button(g,'style-atlas-chip'+(g===category?' active':''),()=>{category=g;detail=null;render()});b.setAttribute('aria-pressed',String(g===category));filters.append(b)})}
    function apply(value){onApply(value);dialog.close()}
    function render(){
      chips();content.replaceChildren();footer.replaceChildren(caption);searchWrap.hidden=!!detail;filters.hidden=!!detail;
      if(detail){
        const p=detail;content.append(button('← 返回全部画风','style-atlas-back',()=>{detail=null;render();content.querySelector('[data-style-id="'+p.id+'"] .style-card-view')?.focus()}));
        const layout=node('div','style-atlas-detail'),art=node('div','style-detail-art'),image=node('img');image.src=p.image;image.alt=p.name+'风格示意';art.append(image,node('span','',p.english));
        const info=node('div','style-detail-info');info.append(node('span','style-atlas-eyebrow',p.group),node('h3','',p.name),node('p','style-detail-description',p.description));
        const tags=node('div','style-card-tags');p.tags.forEach(t=>tags.append(node('span','',t)));info.append(tags);
        for(const [label,text] of [['适合创作',p.use],['视觉建议',p.tip]]){const block=node('section','style-detail-section');block.append(node('h4','',label),node('p','',text));info.append(block)}
        const label=node('label','style-detail-prompt-label','风格提示词 · 可微调后应用'),prompt=node('textarea','style-detail-prompt');prompt.value=p.prompt;prompt.maxLength=6000;prompt.setAttribute('aria-label','风格提示词');label.append(prompt);info.append(label);layout.append(art,info);content.append(layout);
        footer.append(button('恢复预设','style-atlas-secondary',()=>{prompt.value=p.prompt}),button('应用到画风节点 ↗','style-atlas-primary',()=>{if(!prompt.value.trim()){prompt.focus();return}apply(prompt.value.trim())}));
      }else{
        const items=presets.filter(p=>(category==='全部'||p.group===category)&&(!query||[p.name,p.group,p.english,p.description,...p.tags].join(' ').toLowerCase().includes(query.toLowerCase())));
        const summary=node('div','style-atlas-summary');summary.append(node('strong','',category==='全部'?'探索视觉灵感':category),node('span','',items.length+' 种画风'));content.append(summary);const grid=node('div','style-atlas-grid');
        items.forEach((p,index)=>{const selected=current===p.prompt;const card=node('article','style-atlas-card'+(selected?' selected':''));card.dataset.styleId=p.id;
          const view=button('','style-card-view',()=>{detail=p;render();content.scrollTop=0;content.querySelector('.style-atlas-back').focus()});view.setAttribute('aria-label','查看'+p.name+'详情');
          const image=node('img');image.src=p.image;image.alt=p.name+'风格示意';image.loading=index<6?'eager':'lazy';view.append(image,node('span','style-card-number',String(presets.indexOf(p)+1).padStart(2,'0')),node('span','style-card-kicker',p.english));if(selected)view.append(node('span','style-card-selected','✓ 当前画风'));
          const body=node('div','style-card-body');body.append(node('span','style-card-group',p.group),node('h3','',p.name),node('p','',p.description));const tags=node('div','style-card-tags');p.tags.forEach(t=>tags.append(node('span','',t)));body.append(tags);
          const actions=node('div','style-card-actions');actions.append(button('查看详情','style-card-detail',()=>view.click()),button(selected?'再次应用':'应用画风 ↗','style-card-apply',()=>apply(p.prompt)));card.append(view,body,actions);grid.append(card)});
        if(!items.length){const empty=node('div','style-atlas-empty');empty.append(node('b','','没有找到这种画风'),node('p','','试试“水彩”“校园”或“自然光”，也可以直接编辑节点里的自定义提示词。'),button('清空筛选','style-atlas-secondary',()=>{query='';search.value='';category='全部';render()}));content.append(empty)}else content.append(grid);
      }
    }
    search.oninput=()=>{query=search.value;render()};dialog.addEventListener('keydown',e=>e.stopPropagation());
    dialog.addEventListener('click',e=>{if(e.target!==dialog)return;const r=dialog.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)dialog.close()});
    dialog.addEventListener('close',()=>{dialog.remove();onClose?.();if(returnFocus?.isConnected)returnFocus.focus()},{once:true});document.body.append(dialog);render();dialog.showModal();search.focus();return dialog;
  }
  return {presets,find,open};
})();
