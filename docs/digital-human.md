# SenseNova-Realita 数字人接入

入口：`/digital-human.html`。仅登录用户可使用相关API，所有上传与任务按账号隔离。

第一版：RefA2V（人物图+原音频驱动）与RefA2VA（人物图+文本+参考声音）；5—120秒样段、544p、24fps。帧数按模型要求对齐17*n+5，实际输出时长可能略长于输入目标。当前交付界面明确标注离线成片，不宣称实时直播、对话或24小时连续运行已经验收。

任务写入video_jobs并由现有串行队列执行，支持取消。输出保存在MUSIC_DATA/video/jobs/<id>/video.mp4，自动进入视频资产，沿用下载、回收站与永久删除规则。上传音频规范化为24kHz单声道WAV，大小上限50MB。生成输入复制为私有快照，删除原资产不破坏已接受任务。

大文件：/data/bld/digital-human/models（专用权重）、src（LightX2V）、venv（独立依赖）、cache、logs。原有ComfyUI裁剪量化H3权重保持原位，不能直接作为Realita专用Transformer使用。FP8运行仅需原模型配置、音频VAE、视觉编码器所在分片和FP8三组件；无需下载原模型全部BF16 Transformer、文本层、视频VAE权重。

服务配置：/data/bld/digital-human/config.json，或FUGUE_REALITA_CONFIG。仅管理员编辑，前端不接收服务地址或命令。默认GPU 1，使用PyTorch SDPA兼容路径，首次验收关闭编译；AdaLN缓存按上游要求启用。环境复用现有PyTorch库的只读路径，新增依赖安装在独立venv，不升级原平台或原模型环境。

就绪状态同时要求全部权重、环境和validated_marker文件存在。模型下载完成不等于推理验收通过；仅实际生成并检查视频、音频后才创建该标记。失败时保持禁用生成，原平台功能继续运行。

下载：deploy/realita_download.py支持断点续传。服务器systemd下载任务为fugue-realita-download与fugue-realita-fp8-download；HF镜像共享出口可能限流，下载时间不能依据临时文件大小简单估算。被取消的旧下载断点不计入有效完成量。

后续实时能力需要另行实现流式会话管理、TTS/ASR/LLM编排、打断、WebRTC及推流。先实测首段延迟、持续帧率和连续运行稳定性，再开放直播模式。

回退：服务器backups/20261214_before_realita保存改动前代码和数据库，manifest.json记录新增文件与旧文件。回退以代码为主，新增avatar_audio表可保留；不要直接恢复旧数据库覆盖回退后新增的业务数据。模型目录可保留供后续重试。回退前必须确认生成队列空闲。


## 无需上传音频的两种模式（v082）

- `tts`：人物图、完整台词、音色、语速。服务器使用独立Piper环境在CPU本地合成WAV，再由Realita RefA2V驱动。中文华严、英文Lessac两套模型放/data/bld/digital-human/tts/models；第三方许可证与模型卡随文件保留。合成结果超过120秒明确报错，不静默截断。最终时长按真实配音长度更新任务快照。
- `ref2va`：人物图、完整台词、声音描述、动作及目标时长。不上传音频、不调用TTS、不用静音伪造参考。通过进程内LightX2V适配复用Realita的联合音视频采样器，仅建立图像条件；原LightX2V文件不修改。当前LightX2V公开CLI未单列该任务，因此此路径属于赋格适配，必须真实验证后开放，不能把接口单测当作模型效果验收。

`/digital-human/status`返回每个模式capabilities，网页按当前选中模式禁用生成；TTS与Ref2VA分别受tts_validated_marker、native_validated_marker控制。原两种上传音频模式保持兼容。语音文件仍只属于当前账号。


## 缓存兼容修复

Realita causal runner强制要求AdaLN缓存，不能关闭use_adaln_cache来绕过。当前FP8权重中的AdaLN投影本身也是FP8，不能不乘量化尺度直接cast成BF16。`realita_fp8_cache.py`按发布格式使用每行weight_scale还原投影，再通过原上游builder生成缓存；缓存来源明确为当前部署的FP8检查点，不宣称恢复原始BF16精度。部署JSON将dit_original_ckpt指向该FP8检查点，使缓存生成与推理加载使用相同的来源指纹。缓存与两个任务模式均需实际验证。

DeepGEMM在无nvcc时可能以AssertionError而非ImportError退出；入口进程禁用未使用的DeepGEMM导入，不改动其他模型环境或上游源码。

服务器专用环境使用PyTorch 2.10.0+cu128；Transformers固定5.14.1（旧4.57.6缺少Qwen3-VL处理器方法），huggingface-hub 1.33.0、safetensors 0.8.0。不要升级其他业务模型共用的环境。

当前SGL预编译包与PyTorch存在符号ABI冲突。`realita_kernels.py`仅在SGL不可导入时替换本进程的FP8逐行量化和矩阵乘，包括视觉编码器。保留发布权重及其尺度，优先使用PyTorch `_scaled_mm`，不支持时反量化为BF16计算；显存不足直接报错。GPU数值检查相对误差约0.0017。该兼容路径可能影响性能，不能据此宣称实时直播已经达到要求。

Ref2VA的图像参考提交只有KEYFRAME_NOISE_AUG时间步，不能直接使用含参考音频时间步的缓存。入口与离线builder使用相同的进程内cache_plan适配，增加图像单独参考的时间步批次，生成独立ref2va缓存目录及来源校验；原两种缓存保留。构建时设置FUGUE_REALITA_REF2VA=1并使用realita_fp8_cache.py，task仍为refa2av。

任务日志只有JSON对象会作为进度事件消费；数字、列表、字符串和普通模型日志只落盘，不会将已经生成视频的任务误判为失败。

## 画面比例与人物一致性（2026-12-15）

新增任务默认“跟随参考图”，可选择16:9、9:16、1:1、4:3、3:4。输出宽高保存到任务快照，CLI和配置使用相同尺寸；尺寸按32对齐并限制像素预算。固定尺寸分别为960×544、544×960、704×704、768×576、576×768，前两者因模型网格对齐略偏离数学比例。自动尺寸按参考图比例与像素预算计算，也会有少量取整偏差。

reference_image_resize_mode由crop改为match，按比例缩放完整参考图，不居中裁剪、不拉伸。旧任务快照仍保持其原输出比例；新任务不再强制横屏。默认人物描述与附加条件强调保留原姿态、脸型、体型和构图，去除强制面向镜头的描述。用户自行填写的动作指令仍可能要求改变姿态。

以上减少预处理造成的信息丢失，并非身份锁定或逐像素还原。Realita仍会重新生成脸部与身体；参考图遮挡、夸张动作、封面文字、低清脸部和较长生成都可能降低一致性。人脸、身体一致性需用户对同一参考图重新生成后确认，技术测试不能代替这一验收。
