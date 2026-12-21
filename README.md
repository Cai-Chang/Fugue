# 赋格 · Fugue

赋格（Fugue）把音乐、图片、视频、数字人和电商创作放在同一个工作区。可以从一段歌词、一张商品图或一个故事开始，也可以让创作助手先拟定方案，再逐镜修改和执行。

[快速启动](#先启动工作台) · [创作助手](docs/creative-agent.md) · [视频参数](docs/video-studio.md) · [导演工作台](docs/director-workbench.md)

![赋格登录页](docs/images/login.png)

<details>
<summary>查看手机注册页</summary>

<img src="docs/images/register-mobile.png" width="300" alt="赋格手机注册页">

</details>

### 创作助手

从侧栏「创作助手」或视频页的 Agent 进入。选择电商营销、短片导演或画布设计，输入需求或上传参考图。可以使用规则模板，也可以选择 DeepSeek 或兼容的本地模型。确认执行后，助手会按顺序生成所需素材。

![创作助手入口和电商营销需求](docs/images/creative-agent.png)

[蓝色陶瓷杯实例](docs/creative-agent.md)展示如何编辑商品提示词与分镜、将方案送入画布、单独重做镜头，并合成带配音、配乐和字幕的视频。

### 导演工作台与高清输出

导演工作台直接在无限画布节点内操作，接入原生时间轴、素材参考、段间引导、选段重做、导演包导入导出，以及精修、修脸和视频超分组件，默认中文界面。

视频创作页提供四档分辨率：480P、768P 使用原生 H3；1080P、2K 先生成 768P，再通过 Open-H3-Regenerate 高清重生成并保留原音轨。2K 对应 2560×1440（16:9）；视频 4K 暂不开放。高清重生成需要额外权重和独立运行环境，仓库不包含模型权重、密钥或账号数据库。

详见[导演工作台使用说明](docs/director-workbench.md)、[导演节点验收](docs/director-native-acceptance-20261216.md)与[高清分辨率接入及验收](docs/open-h3-resolution.md)。

### 音乐创作

![赋格音乐创作界面](docs/images/music-studio.png)

### 视频创作

![赋格视频创作界面](docs/images/video-studio.png)

视频创作支持 MiniMax H3，图片创作支持 Qwen Image 和 H3 Image。可从历史记录载入参数，复用提示词与参考图。详见[视频创作与参数面板](docs/video-studio.md)、[H3 模型接入](docs/video-integration.md)与[图片模型接入](docs/image-integration.md)。

### 数字人

上传人物参考图，选择音频驱动、自动配音或原生音视频生成。可用模式由服务器上的 SenseNova-Realita 推理环境决定。

![数字人视频创作界面](docs/images/digital-human.png)

### 灵感画境与创作入口

![灵感画境](docs/images/creative-canvas.png)

灵感画境支持图片生成、分镜脚本、逐镜视频生成与片段拼接节点，以及账号内素材库、18种画风图鉴、节点尺寸调整、连线插入节点与撤销，以及账号内自动保存。连接时显示虚线预览，悬停时显示渐隐流纹；右键或双击可操作连线。创作锦囊提供四类可编辑提示词模板；快捷入口连接最近画境、素材空间、生成记录与草稿。详见[灵感工作区](docs/creative-workspace.md)。

### 空间预演与白模转成片

在三维工作室安排人物走位和相机轨迹，连接「空间预演」与「白模转成片」。H3 可选择深度、骨骼、轮廓边缘、建筑线条或深度与骨骼联合控制。Wan 2.1 Fun Camera 使用场景首帧与相机轨迹。详见[操作与部署说明](docs/whitebox-to-final.md)。

![古巷漫步样片，从背面经侧面绕至正面](docs/images/motion-duo.png)

古巷漫步 · H3 深度与骨骼联合控制实测，8 秒，480P，24 FPS。画面依次展示跟拍、侧绕和人物走出牌坊的过程。

### 电商创作

在同一个工作区制作商品主图、场景图、海报和广告视频。下方截图来自实际工作区，最近创作展示了同一款蓝色陶瓷杯的图片和视频。

![赋格电商创作工作区](docs/images/commerce.png)

### 视频预览与生成记录

![蓝色陶瓷杯视频预览](docs/images/video-preview.png)

![独立视频生成记录](docs/images/video-history.png)

### 我的资产

按音乐、视频或图片浏览和下载生成的作品。删除后可在回收站恢复或永久删除。

![蓝色陶瓷杯广告的成片、分镜、详情长图和商品图](docs/images/assets.png)

## 当前功能

- **账号与权限**：注册、登录、退出；用户项目、文件和任务隔离；管理员管理历史项目及共享模型服务。
- **两种纯歌词模式**：YuE2 自动规划旋律与和弦（A），或跳过显式曲谱规划直接生成（B）。
- **双模型通道**：保留 ACE-Step 原版生成，YuE2 使用独立进程和独立虚拟环境。
- **风格预设**：A/B试听版、摇滚、民谣、流行、R&B、抒情、电子、爵士、国风，支持自由编辑提示词。
- **曲谱工具**：Word文本简谱、TXT、单旋律MIDI、ABC导入，配字校准、句尾换气和MIDI导出。
- **任务与结果**：持久化队列、取消、重试、原生WAV下载、真实阶段进度、项目和生成记录回收站。
- **统一界面**：原生 HTML/CSS/JavaScript，音乐与视频独立页面、共用可折叠侧栏、浅紫与暖白配色、统一字体及手机布局；登录页同时呈现音乐与视频元素。
- **视频生成**：MiniMax H3 INT8 接入已有授权运行环境，支持首帧、尾帧与参考图联合输入；按模型能力选择画幅、时长与清晰度。
- **参考图绑定**：描述中使用 `@图N` 指定用途，按唯一素材 ID 传入模型；删除后复用空号，同步后端停用旧素材，支持点击放大查看。
- **视频结果与历史**：输入框下方切换本轮最近5个版本；预览、下载、载入参数、换随机种子重新生成；独立记录页提供搜索、状态筛选与分页。
- **图片生成**：Qwen Image 2512 / Edit 2511 与 MiniMax H3 Image BF16，支持 `@图N` 参考绑定、逐模型画质档位、PNG预览下载与独立图片记录。H3 Image 当前采用 LCM 采样器。
- **灵感工作区**：可保存的自由画布、便签和媒体卡片、素材空间、最近编辑及创作锦囊提示词模板。
- **创意草稿**：视频、图片和文本草稿按账号保存在当前浏览器。创作助手的方案和执行状态保存在服务器。

## 架构

```text
浏览器 → FastAPI / Uvicorn → 创作方案与 SQLite 任务队列 → 后台执行器
                           ├─ ACE-Step本机HTTP服务（默认GPU0）
                           ├─ YuE2独立推理子进程（默认GPU1）
                           └─ H3授权运行环境桥接（与YuE2互斥使用GPU1）
                           → 磁盘文件 + SQLite资源索引
```

前端无需Node构建。音乐与视频队列分别串行执行，YuE2 与 H3 互斥使用 GPU1，ACE-Step 可在 GPU0 同时工作；部署时使用一个 Uvicorn worker。账号、项目归属、会话与任务状态保存在SQLite，文档、模型、音视频保存在磁盘。

## 先启动工作台

建议Python 3.12。以下为Linux/macOS shell示例；模型推理部署目前按Linux/CUDA环境配置。

```bash
git clone https://github.com/Cai-Chang/Fugue.git
cd Fugue
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 18080 --workers 1
```

访问 `http://127.0.0.1:18080`。首次启动生成 `runtime/initial-admin-password.txt`，管理员账号为 **admin**；登录密码读取该文件。也可以在首次初始化前通过进程环境变量 `MUSIC_ADMIN_PASSWORD` 设置管理员密码。

页面可注册普通账号。修改初始密码文件不会修改已保存的账号密码。已有部署升级时，原共享管理员密码、会话和历史项目会自动迁移给admin，新的普通用户只能访问自己的资料。

仅启动网页不会安装生成模型。模型未就绪时生成按钮会禁用，账号、项目和界面功能仍可使用。

## 配置音乐模型

### YuE2

平台使用 `m-a-p/YuE2-3B` 与 `m-a-p/YuE2-Vae`。源码提交、模型revision、文件校验值记录在 [config/yue2-models.json](config/yue2-models.json)。权重和第三方源码通过脚本另行下载，不随本仓库分发。

```bash
# 只下载固定版本源码；不下载权重
.venv/bin/python scripts/fetch_yue2_source.py

# 下载并核对固定版本的模型文件（体积较大）
.venv/bin/python deploy/download_yue2.py

# 独立推理环境；需要匹配硬件的CUDA驱动与PyTorch运行环境
python3 -m venv .venv-yue2
.venv-yue2/bin/python -m pip install ./vendor/YuE2

# 阅读模型许可，并确认仅进行非商业研究测试后执行
.venv-yue2/bin/python scripts/configure_yue2.py --enable-research
```

推理进程默认使用 `CUDA_VISIBLE_DEVICES=1`，内存预算为32 GiB。单GPU环境需要按硬件修改 [app/yue2_backend.py](app/yue2_backend.py) 的设备选择；推理预算在 [deploy/yue2_worker.py](deploy/yue2_worker.py)。模型环境与平台环境应分开，避免升级相互影响。

### ACE-Step

另行部署 [ACE-Step 1.5](https://github.com/ACE-Music/ACE-Step-1.5) 的 `acestep-v15-turbo` 服务。平台通过 `ACE_URL` 调用 `/health`、`/release_task`、`/query_result` 等接口，默认地址为 `http://127.0.0.1:18011`。参考部署的固定提交为 `ca1e85fe9430179831e6bc6be790c332190a3866`。

## 生成操作

视频接入需要已安装且已获得相应许可的 H3 运行环境，并不是下载本仓库即可推理。将 [H3 配置示例](config/h3-service.example.json) 复制到私有配置文件，填写已有后端目录、独立 Python 路径及运行选项，通过进程环境变量 `FUGUE_H3_CONFIG` 指定它，再启动平台。示例路径需按实际安装修改；工作流文件、运行器、模型权重和授权不随本仓库分发。详见 [H3 接入与图片绑定](docs/video-integration.md)。

1. 注册或登录，创建项目，填写完整歌词。
2. 选择YuE2，再选择纯歌词自动作曲A或纯歌词直接生成B。
3. 点击风格预设并编辑提示词，然后生成；纯歌词模式不传入ABC或参考音频。
4. 查看任务阶段，完成后试听与下载。需要按谱时切换到对应模式并校对ABC。

歌词可用 `[Verse 1]`、`[Pre-Chorus]`、`[Chorus]`、`[Bridge]`、`[Outro]` 分段，每个完整乐句独占一行。示例见 [samples/example-lyrics.txt](samples/example-lyrics.txt)。

**进度条表示实际阶段进度**：音乐生成总量未知时显示动态条；合成、解码显示真实完成步数的比例，不伪造整首百分比。完成音频不代表唱词或听感已通过验收。

结束后的记录可以删除并从记录回收站恢复，音频文件保留；运行中需先取消并等待停止。轮询进度不会重建稳定记录中的播放器。

## 测试

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python scripts/fetch_yue2_source.py
.venv/bin/python -m pytest -q
```

单元/API测试不需要GPU或模型权重。原生产环境验收为26项通过；公开源码中的私人Word专项验收默认跳过，可通过 `FUGUE_PRIVATE_SCORE_FIXTURE` 指定原验收文档后运行。其他测试继续覆盖注册登录、权限隔离、曲谱转换、任务生命周期、阶段进度、删除恢复和回退保护。

## 配置与目录

| 项目 | 默认值 / 说明 |
|---|---|
| `MUSIC_DATA` | `./runtime`，数据库、上传文件与输出目录 |
| `ACE_URL` | `http://127.0.0.1:18011` |
| `MUSIC_ADMIN_PASSWORD` | 首次初始化时可选；未设置则生成密码文件 |
| `COOKIE_SECURE` | HTTPS部署设置为 `1` |
| `FUGUE_H3_CONFIG` | 已有 H3 安装的私有配置文件路径；不提交真实配置 |
| `app/` | API、账号权限、模型适配、网页 |
| `deploy/yue2_worker.py` | YuE2原生推理入口 |
| `scripts/` | 固定版本源码下载、模型就绪配置 |
| `tests/` | 自动化测试 |
| `models/`、`vendor/` | 本地下载内容，Git忽略 |

应用不自动加载 `.env`，示例变量见 [.env.example](.env.example)。备份时应同时保留数据库、文件、账号归属与模型配置；`deploy/rollback_v010.py` 是历史备份恢复辅助工具，运行需要原部署的备份清单，并非新安装的一键恢复脚本。降级到共享管理员版本时会撤销全部登录会话。

## 当前限制与来源

- 生成仍可能漏词、错词、重复或跳句，需要试听检查。
- 曲谱是生成条件，不是强制逐字逐音控制；现有验收未证明稳定的绝对八度跟随。
- 纯歌词模式没有精确目标秒数接口；3—4分钟等要求是提示，输出不靠裁切或变速凑时长。
- 目前为单机研究平台，未实现分布式调度、邮件验证、找回密码或自动唱词修复。

音乐生成使用 [YuE2](https://github.com/multimodal-art-projection/YuE) 与ACE-Step；界面视觉参考 [Creative Tim UI](https://github.com/creativetimofficial/ui)。第三方源码、模型和生成内容的使用条件分别遵循各自许可。当前YuE2接入配置为非商业研究模式，商用须取得相应模型授权。

本次源码发布不包含私人原稿歌词、音频、账户数据库、密码、模型权重、服务器凭据和历史一次性实验交付文件。本项目尚未指定独立许可证，不能将第三方组件的许可证视为整个项目的授权。

## 全屏音乐登录页

登录与注册使用全屏分层音乐场景和居中悬浮卡片；完整SVG音符、前后景谱线、光晕与声波提供缓慢动效。右上角可暂停或恢复，遵循系统减少动画偏好并支持用户明确开启。四种屏幕尺寸经过浏览器验证；账号接口、项目权限和模型推理保持原有行为。

## MP3与原始WAV双下载

生成记录同时提供下载MP3和下载原始WAV。新生成的ACE-Step、YuE2与旋律试听在原始音频完成后自动尝试生成MP3；历史音频首次请求MP3时转换并缓存。MP3采用FFmpeg/libmp3lame、256 kbps，CPU转换，原始WAV不覆盖；MP3转换失败不会触发重新生成音乐，仍可下载原始WAV。

服务器需要安装含libmp3lame编码器的FFmpeg（Ubuntu/Debian可用sudo apt-get install ffmpeg），也可通过进程环境变量FFMPEG_BINARY指定程序路径。转换使用临时文件后原子替换，同一音频复用缓存，最多同时执行两次转换。新增asset_derivatives映射，并复用job_assets的mp3角色。下载前后均验证项目权限。

GET /api/v1/assets/{aid}/download默认下载原文件，附加?format=mp3获取MP3，不改变旧下载地址。29项测试覆盖历史格式导出、缓存、并发、权限和失败后原始文件可用性；真实原生歌曲导出与ffprobe验证通过。界面验收使用无账号数据的模拟响应，真实下载另在服务器内验证。

歌词助手：支持 DeepSeek 线上 API 和预留本地接口，生成/整理歌词、预览填入及任务歌曲命名；详见 [歌词助手](docs/lyrics-agent.md)。

曲谱编辑：音高、时值与唱词可直接输入；每行“＋”拆分当前音符并保留总时值，“−”删除当前音符并保留其余音符起点（末尾删除会缩短尾部）。支持末尾添加音符及当前草稿最多30步撤销。时值修改检查音符重叠与1/32音符网格；谱面修改会清空旧ABC，按谱生成前须重新转换。保存后可通过历史版本恢复。编辑逻辑测试：`node --test tests/score_operations.test.cjs`。


### 近期界面与画布更新

- 画布支持五步短剧指引、JSON导入和可撤销的只读快照分享。
- 保存状态使用紧邻画布名称的云朵标识，绿色表示已保存，灰色表示未保存，悬停可查看说明。
- 灵感广场展示主动发布的图片和视频，附提示词、参数与复用入口。
- 音乐创作与相关界面采用黑色为主的文字，新建音乐项目入口移至主区域小卡片。
- 画布左侧节点、素材库和任务标签字号调整为12px。

详细操作和当前能力边界见[创作空间说明](docs/creative-workspace.md)。


### 资产中心与统一回收站

全站侧栏提供“资产”和“回收站”入口，按当前账号汇总生成的音乐、视频、图片，支持搜索、预览和下载。音乐提供MP3与原始音频下载；删除先移入回收站，可恢复或确认永久删除。上传的参考文件及MP3缓存不重复列为作品。永久删除清理原文件及下载缓存，保留生成历史；独立发布作品和分享快照须分别撤回。

侧栏不再展示音乐项目列表，已有项目通过音乐创作主区域的下拉框切换。详见[资产中心说明](docs/asset-center.md)。


### 分镜、逐镜视频与片段拼接

- 新增分镜脚本节点，支持镜头编辑与排序、专属文字/图片输入、AI预览确认、逐镜视频输出。整体输入/输出点分别位于剧情输入框两侧。
- 视频节点提供提示词、参考图映射和模型参数面板，手动提交现有视频队列，支持取消、刷新恢复、结果下载与资产中心。
- 新增CPU片段拼接节点，支持2—40个视频排序、统一比例/清晰度/帧率及保留声音或静音，顺序硬切导出MP4。
- 素材库隐藏任务参考图副本，保留原素材与任务文件；修复节点层叠、连续添加镜头、端口显隐和下载文字点击范围。

详见[分镜脚本](docs/storyboard.md)、[逐镜视频](docs/canvas-video.md)、[素材副本隔离与片段拼接](docs/asset-dedup-concat.md)。

## 数字人与空间预演

- [SenseNova-Realita 数字人](docs/digital-human.md)：音频驱动、参考声音、自动配音和原生 Ref2VA；当前验收范围为离线短片。
- [数字人修复验收](docs/realita-repair-acceptance-20261214.md)
- [空间预演](docs/spatial-previs.md)与[白模转成片](docs/whitebox-to-final.md)
