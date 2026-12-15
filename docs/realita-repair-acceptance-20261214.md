# Realita 修复验收（2026-12-14）

部署：192.168.210.10:18080，应用/data/bld/ai-music，模型与独立环境/data/bld/digital-human。

修复了缺少nvcc引起的可选DeepGEMM导入失败、Qwen3-VL处理器版本不兼容、SGL与PyTorch符号ABI冲突、FP8 AdaLN投影未正确还原及Ref2VA缺少图像单独参考时间步缓存。模型3个FP8组件已逐文件SHA256校验；未下载整套原始BF16 Transformer。

网页任务额外修复：普通数字日志被json.loads成功解析后没有.get方法，曾导致视频已生成但任务被标为失败。现在仅消费JSON对象事件。

## 真实推理

| 模式 | 输出时长 | 包含视频和音频 | 上传/后台参考音频 |
|---|---:|---|---|
| RefA2V | 5.175秒 | 通过 | 需要 |
| RefA2AV | 5.175秒 | 通过 | 需要参考声音 |
| TTS → RefA2V | 3.750秒 | 通过 | 用户无需上传，后台合成 |
| Ref2VA | 5.175秒 | 通过 | 没有audio.wav，不调用TTS |

以上耗时含启动约53—66秒；不是实时能力验收。抽帧可见人物嘴部及手部变化、外观和背景基本保持，完整台词准确率、口型同步与声音自然度仍需试听验收。原生样片音频检测非静音，mean_volume -16.1dB。

## 网页后端链路

以admin账号通过真实HTTP登录、上传人物图、提交自动配音任务，经历queued → running → succeeded；任务ce7bd27376cb480bb60124f5fd269f32。下载接口200，video/mp4，135886字节；ffprobe检出960×544视频与音频，时长2.333秒（台词“你好，欢迎使用赋格。”）。四种模式capabilities均ready=true。验收记录保留在admin账号下。

22项数字人接口及日志回归测试通过，桌面/手机四模式界面检查通过。本地修复文件与服务器SHA256一致。其他业务队列空闲后才重启平台服务；服务active。

服务器报告：/data/bld/digital-human/acceptance/report.json、noaudio-report.json、platform-report.json。依赖版本与代码指纹：/data/bld/digital-human/runtime-versions.json。

回退代码保存在/data/bld/ai-music/backups/20261214_realita_torch_kernel；另有接入前备份。不覆盖数据库回退，以免丢失新增用户数据。模型、下载断点与原模式缓存保留。

当前支持离线短片，未验收长时间直播、实时对话或120秒上限的完整稳定性。
