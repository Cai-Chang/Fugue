# 歌词助手（2026-12-07）

在工作台“演唱歌词”上方点击“歌词助手”。可按主题生成完整歌词，或整理已有歌词为 `[Verse 1]`、`[Pre-Chorus]`、`[Chorus]`、`[Bridge]`、`[Outro]`。结果先预览，再将歌曲名称和歌词填入草稿，支持撤销；保存版本或生成歌曲后持久化。新歌会清除旧歌的曲谱草稿，历史版本保留。助手不会自动生成音频。

“模型连接设置”默认 DeepSeek 官方 API `https://api.deepseek.com/chat/completions`，默认模型 `deepseek-flash`（可改）；填写 Key 后“保存并测试连接”。仅整理中文/英文段落标题不需要 Key；勾选大模型整理时，后端校验正文字符、顺序及重复段落，不一致即拒绝。生成结果须包含至少两段主歌、两段副歌，截断或非法 JSON 不填入。模型仅接收主题、风格、待整理歌词和结构要求，不具备执行命令或访问文件的工具。

API Key 按登录账号单独保存在 `$MUSIC_DATA/llm-secrets/<user-id>.json`，目录权限700、文件600，原子替换；以服务器文件权限保护，未声称加密存储。接口只返回是否配置，不回显 Key；空白保留，删除按钮清除。Key 不写入版本、生成记录或导出请求。请将该目录排除在 Git、公开备份及下载目录之外。管理员应妥善保护服务器及私有备份。

本地调用通过同一 Provider 接口预留；服务管理员配置 `LYRICS_LOCAL_BASE_URL`（OpenAI兼容根地址，如 `http://127.0.0.1:8000/v1`）、`LYRICS_LOCAL_MODEL`，可选 `LYRICS_LOCAL_API_KEY`，重启平台后生效。不接收浏览器传入的任意服务地址，当前不下载或部署本地语言模型。界面可选择本地模式，未配置时明确返回503。

新增接口（均需登录及原有来源校验）：`GET/PUT /api/v1/lyrics-agent/settings`、`POST /api/v1/lyrics-agent/test`、`POST /api/v1/projects/{pid}/lyrics-agent`。生成请求为 `{mode:"generate",theme:"主题",style:"风格"}`；整理为 `{mode:"format",source:"完整歌词",use_model:false}`。响应为 `{title,sections:[{type,lines}],lyrics,warnings,model,usage?}`。每账号同一时刻仅一个模型请求，不自动重发可能已计费的请求。

任务提交增加可选 `title`，为空时取选定谱面版本的 `title`。标题作为任务快照保存，生成记录主标题与WAV/MP3下载名称采用歌曲名；后续改名不会更改旧任务，历史无标题任务维持原显示。生成引擎参数保持原流程。


主题创作仅传入本次主题和音乐风格，由模型独立创作并命名，不传入旧标题或旧歌词；整理模式才传入原稿。每次点击重新调用模型，没有固定歌曲结果缓存；模型输出仍可能偶然重复。
