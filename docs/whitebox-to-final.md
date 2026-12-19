# 白模转成片

在灵感画境将「空间预演」的输出连到「白模转成片」，进入三维工作室保存并渲染 5 至 15 秒的白模。在成片节点选择控制模式，生成并检查控制预览，再提交成片。切换模式、场景、清晰度或深度范围后需要重新生成预览。

![古巷漫步实测](images/motion-duo.png)

## 选择控制模式

| 模式 | 输入与用途 |
| --- | --- |
| H3 深度 | Blender 相机深度，近亮远暗，适合观察空间和景别 |
| H3 骨骼 | 人物关节投影，需有可见人物 |
| H3 轮廓边缘 | 从深度帧提取 Canny 边缘 |
| H3 建筑线条 | 从墙、门和方块的深度帧提取直线，忽略人物 |
| H3 深度与骨骼 | 实验模式，串联两路控制，强度分别为设置值的 0.65 和 0.55 倍。预览显示深度，ZIP 另含骨骼图 |
| Wan 2.1 Fun Camera | 仅绑定一张场景图作为首帧。使用相机矩阵与视角，预览显示机位参考，不控制人物骨骼 |

H3 可选择 480P、720P 或跟随白模。人物外观和面部细节需绑定对应人物，也可添加场景或画风参考。保持场景、文字、参考图、种子和参数一致，分别生成不同模式的结果，在「同条件成片对照」同步播放。生成结果可能出现遮挡、人物身份和运动偏差。

控制帧按 24 FPS 导出，原生画布按 32 像素对齐，输出居中裁剪。H3 末尾补帧用于匹配模型长度，导出时去除。Wan 将相机轨迹采样为 81 帧并归一化平移，按原时长重定时至 480P、24 FPS。两者均不能保证逐帧复现白模。

## 运行环境

沿用已授权的 H3 参考图环境、Blender 和 FFmpeg。将 [控制序列加载节点](../deploy/fugue_motion_comfy.py) 与 [相机节点](../deploy/fugue_camera.py) 放入配置的 ComfyUI 根目录下的 `custom_nodes/`，保留文件名。骨骼与边缘处理需要在 `h3_python` 环境安装 OpenCV 和 NumPy。权重另行准备。

- [H3 Fun ControlNet](https://huggingface.co/Comfy-Org/MiniMax-H3) 使用 `models/model_patches/minimax_h3_fun_controlnet_union_pruned_int8_convrot.safetensors`。
- [Wan 2.1](https://huggingface.co/Comfy-Org/Wan-2.1) 从 `split_files/` 按子目录放入 `models/`，使用 `diffusion_models/wan2.1_fun_camera_v1.1_1.3B_bf16.safetensors`、`vae/wan_2.1_vae.safetensors`、`text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors` 和 `clip_vision/clip_vision_h.safetensors`。当前相机分支复用原有的 H3 进程和授权检查。
