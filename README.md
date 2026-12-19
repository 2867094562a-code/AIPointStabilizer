# AI Point Stabilizer · Windows 预览版 0.2.0

轻量中文桌面工具，使用 Tk、NumPy 和无 GUI 版 OpenCV。视频解码、跟踪与画面补偿在本地完成，不依赖 CUDA、PyTorch 或浏览器运行时。显卡不承担推理，不要求 4GB 显存常驻。未在 RTX 3050 实机跑分。

## 轻剪辑和 60 fps

先导入并分析视频，再点「轻剪辑 · 60 fps」。以秒输入剪辑入出点或使用当前帧。五个速度节点沿原片区间等距排列，上下拖动可设 0.5–2.0 倍速，节点间平滑过渡。应用曲线后保存项目即可下次修改。普通预览和主窗口导出仍按原速工作。要使用曲线请在轻剪辑窗口内点「导出 60 fps」。

默认长边 1920，不放大小图。可勾选原分辨率。需要 FFmpeg 和 ffprobe。使用输出时钟反查源帧，DIS 双向光流在相邻帧之间合成，突变处回退到近邻帧。慢动作、遮挡、反光边缘可能出现变形。原声按同一速度曲线重采样，音高会变化，可关闭。当前界面每次编辑一个连续片段，不含多轨拼接。

小米 MiMo 使用官方按量接口，输入自己的密钥后点「生成建议」，发送文字要求和按半秒汇总的位移、抖动、跟踪质量及帧率时长。返回剪辑区间、速度曲线和说明，用户可修改后导出。界面不保存密钥。使用该服务会产生费用。

## 开始使用

从 Releases 下载 Windows x64 ZIP，完整解压后打开 AIPointStabilizer.exe。导出需系统 PATH 已有支持 libx264 和 AAC 的 FFmpeg，下载见 https://ffmpeg.org/download.html 。预览静音，导出保留首条音轨并转为 AAC。

1. 导入恒定帧率视频。建议每次处理一段连续镜头。素材库切换会重置分析，请先保存项目。
2. 自动模式适合静止背景占多数的手持视频。单点和多点请在首帧选纹理清晰的角点，多点尽量选择同一刚性物体，点间距离越大越容易估计旋转。AI 框选请拖动矩形包围目标。
3. 点击开始分析。自动模式使用双向 LK 一致性检查、RANSAC 相似变换、轨迹滤波。单点只约束平移，多点支持旋转和可选缩放。AI 模式结合 ViTTrack 和局部光流。单点与多点跟踪失效时尝试在附近重新匹配首帧图块。
4. 拖动白线对比，空格播放，方向键逐帧。下方曲线为 X/Y 运动，红色标记表示跟踪质量偏低。质量值是启发式指标。非自动模式可在分析后的原始视图按 Shift 点击目标中心修正，右键移除当前帧修正。修正偏移在关键帧之间线性插值，末次偏移持续到结尾。
5. 锁定首帧位置适合定点跟踪。想保留运镜时取消锁定，提高运镜保留。提高平滑程度会延长平滑时间。自动裁切使用全片固定放大倍数，超过上限以镜像补边。
6. 保存 .aps 项目可恢复参数、轨迹与修正点，原视频路径需要保持有效。导出为 H.264 MP4，原分辨率渲染，奇数边长补至偶数。请先检查测试片的音画同步和边缘。

## 模型服务

首次 AI 框选从 [OpenCV Zoo](https://github.com/opencv/opencv_zoo/tree/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/object_tracking_vittrack) 下载独立的 714726 字节 ONNX 权重并验证 SHA-256，缓存到 %LOCALAPPDATA%/AIPointStabilizer/vit.onnx。无需 API Key，其他跟踪模式完全离线。离线安装可将同一权重放在该位置，校验值见 engine.py。第三方许可证见 notices。

主窗口模型服务用于文字调参。选择服务并核对地址，输入模型 ID 和密钥，发送后将返回值限制在四个滑块的范围内。仅发送调参要求及参数定义，不发送画面、文件名或轨迹。密钥不写入项目。远程服务使用 HTTPS，本机地址可用 HTTP。可能产生服务商费用。

预设小米 MiMo、OpenAI、Claude、Gemini、DeepSeek、通义千问、豆包、智谱、Kimi、MiniMax、文心、Grok、Mistral、OpenRouter、硅基流动、Ollama、LM Studio、vLLM 和自定义兼容服务。Claude 使用 Messages，其余使用 Chat Completions。地址是基础 URL，按账户区域和可用模型修改。MiMo 剪辑已联网验证，其他服务已做本地模拟协议测试，未逐家联网验证。暂不支持专用视频推理 API、Responses-only 模型或需要额外签名的接口。

## 从源码运行

Windows x64，使用带 Tk 的 Python 3.10，PowerShell 下运行

~~~powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python main.py
.venv\Scripts\python -m unittest
.venv\Scripts\python -m pip install pyinstaller==6.22.3
.\build.ps1
~~~

测试首次运行需下载模型。框架使用 [OpenCV](https://github.com/opencv/opencv)、[NumPy](https://github.com/numpy/numpy) 和 [FFmpeg](https://ffmpeg.org/)。发行包不含独立 FFmpeg 命令行程序或模型。芯片性能、编码速度和可用内存会影响处理时间。分析长边最多 800 像素，顺序读取帧，仅保留短期图像、缩略图及轨迹，视频分辨率不会因分析代理而降低。

## 范围与限制

当前为预览版，支持单镜头、首帧选点、单个 AI 框。暂不支持跨镜头重识别、多主体独立跟踪、自动分镜、批处理和可变帧率时间戳还原。快速运动、遮挡、弱纹理和强视差可能导致漂移。高分辨率视频可尝试导出，尚未对 4K 长片作压力测试。
