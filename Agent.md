# AI Point Stabilizer · Agent 工作指南

这是一个 Windows 本地视频稳定工具。目标是在 4 GB 显存级别的电脑上完成专业点跟踪，同时保持桌面界面轻量。当前含 Vulkan 快速预览及 CPU 回退。请先阅读 README.md 确认功能边界，不要将设计计划当作已经实现的功能。

## 文件与职责

| 文件 | 维护范围 |
| --- | --- |
| mobile/ | Android Java 和 C++ 测试版，构建、测试见 mobile/README.md |
| lanpanel.py / lan.py | 主机窗口、网卡选择、网页与 MCP 入口 |
| lanjobs.py / presets.py | 共用预设、临时目录、串行队列与子进程 |
| web/ / test_lan.py | 免配对客户端与局域网测试 |
| projects.py / delivery.py / formats.py / exchange.py | 本机账户保护的工程、串行导出、编码预设和剪辑交换文件 |
| batch.py | 多素材裁剪、参考帧校验、参数暂存和串行分析 |
| desktop.py | Windows 主界面、分段选择、开关、工具栏和窗口尺寸适配 |
| studio.py | 主时间轴直接编辑、预览传输与素材库 |
| preview.py | 后台 JPEG 代理、声音和插帧显示，禁止从工作线程访问 Tk |
| stabilize.py / test_stabilize.py | 局部线性趋势、冲击检测、按片段推荐和暗景回归 |
| shape_track.py | 轮廓融合、旋转缩放趋势、预判裁切边界 |
| main.py | Tk 中文界面、后台任务、原始与稳定预览、轨迹修正、项目读写 |
| engine.py | 视频解码、光流与 AI 跟踪、轨迹平滑、裁切、FFmpeg 导出 |
| retime.py | 速度曲线、光流插帧、音频重采样和 60 fps 导出 |
| product.py | 商品主色标志、位移边界 |
| vision.py / test_advisor.py | 用户开启的多帧视觉建议、裁剪边界与模拟接口 |
| boxtrack.py / test_subject_motion.py | 遮挡、紧凑目标、包装表面和瓶盖几何 |
| mobile/src/Lid.java | 安卓低分辨率轮廓拟合与异常帧过滤 |
| neural.py | 模型校验、RIFE 独立进程与回退 |
| rhythm.py | 音频起音、内置配乐、卡点求解 |
| mimo.py | 运动统计与 MiMo 剪辑建议 |
| vault.py / mobile/src/ModelStore.java | Windows DPAPI 与 Android Keystore 加密保存用户选择的服务配置 |
| providers.py | 服务地址、协议适配及建议参数的范围校验 |
| test_core.py | 已知位移合成片、四种跟踪模式、渲染结果检查 |
| test_api.py | 两种 API 协议的本机模拟服务，无需真实密钥 |
| build.ps1 | 构建独立目录和 Windows ZIP |
| deploy.ps1 | 校验解压结果并建立当前用户的桌面快捷方式 |

## 在这台电脑上工作

源码位于 E:\AIPointStabilizer，部署副本位于 E:\Apps\AIPointStabilizer-0.11.3。只在源码目录修改代码，工作区的 dist 是可重建产物。部署副本独立于源码，不会随着 git pull 自动改变。当前用户的模型缓存在 %LOCALAPPDATA%\AIPointStabilizer。视频及 .aipoint、.aps、.apsbatch 文件归用户所有，发布时排除。

在 PowerShell 中执行下列命令，首次配置按 README 创建虚拟环境。避免使用全局 Python 中的多份 OpenCV。

~~~powershell
Set-Location E:\AIPointStabilizer
git status --short
.venv\Scripts\python -m unittest -v
.venv\Scripts\python main.py
~~~

打包前关闭正在使用 dist 的预览窗口。执行 .\build.ps1 后核对 dist 下的 ZIP，解压到独立目录进行启动检查。首次安装可运行 .\deploy.ps1。已有安装请使用新的版本目录并在验证后切换快捷方式，不要覆盖用户文件。源码发布用 git，压缩包用 GitHub Releases，推送前确认目标账号和仓库可见性。

## 关键约束

- UI 只在 Tk 主线程刷新。解码、推理、导出和远程请求通过后台任务返回结果。保持取消操作有效。
- 跟踪点使用相对坐标，框为左上角 x、y 加宽高。rows 各列依次为分析图的锚点 x、y、旋转弧度、对数尺度、跟踪质量。矩阵由分析尺寸映射到预览和原图。修改几何逻辑后比较预览与导出。
- 长视频按帧读取，缓存轨迹及少量图像。不要引入整段视频常驻内存或随主程序分发的大模型。新模型按需加载，核对许可证、固定版本及校验值，并保留 CPU 路径。
- 本地模式不发送画面。模型服务调参默认只发送文字要求和参数定义。勾选运动统计或主动生成剪辑建议时，才发送保留段统计。用户勾选视觉分析并主动生成建议时，才允许发送抽样图和节拍时刻到用户选择的模型服务。不得将密钥写入仓库、日志、项目或截图。新增协议用本地模拟服务验证。
- 导出写临时文件后替换目标，不能覆盖输入视频。注意恒定帧率限制，测试音频时用 ffprobe 核对视频和音轨时长。

## 验收清单

1. 自动、单点、多点、AI 框选四种模式跑通，记录测试视频类型、分辨率、误差与硬件。合成片数据不能代表真实遮挡表现。
2. 手工检查中文路径、首帧选点、逐帧、对比线、Shift 修正、右键撤销、项目重开、取消任务及音视频导出。
3. 核对安装包中没有 .venv、用户素材、密钥或模型。压缩包解压后在未激活虚拟环境时运行。外部 ffmpeg 需可发现。
4. 报告实测范围。没有 RTX 3050 4GB 真机或第三方密钥时，明确标出未测项目。

## 0.3 回归要点

- 不要把 ncnn 推理合并回 Tk 进程。自定义层及 ncnn.Mat 的输入数组须持有强引用，直到 net.clear 或完成 clone。构建采用独立 ncnn wheel，见 README。
- 首次打开项目或最小化时，时间轴宽度不足应跳过绘制。打包后可执行 AIPointStabilizer.exe --check-rife 验证子进程和回退，结果在本机模型目录的 check-rife.txt。
- 测试输出端卡点，勿用源时间代替变速后时间。更新项目时保留旧版 .aps 默认值。

## 0.4 回归要点

使用两个真实项目验证时间轴、拖动节点、配乐波形、卡点和三种插帧模式，检查播放结束、快速切换素材和关闭时的进程释放。时间轴按源时间绘制，播放和声音使用变速后的输出时钟。用成片重新测量目标中心和局部相似变换，不能只测试补偿矩阵本身。

## 0.5 回归要点

1. 先运行 python -m unittest -v。Vulkan 设备可用时，应覆盖快速模型与 GPU 子进程退出后转 CPU。打包后 --check-rife 的 backend 是首次推理的设备，fallback 指人工结束子进程后实际选择的后端。
2. ncnn 快速预览依赖锁定的 RIFE 4.6 模型节点 164 和 170，输出四通道流和一个待做 sigmoid 的遮罩。导出保留 327 和 332。升级模型需核对形状和取值范围。预览队列不能跨越素材或编辑世代。
3. 边界测试应同时检查基础裁切、输出画面及外圈映射的单调性，特别留意瓶盖反光和盒身直边。低裁切、商品环绕、盒装防抖为不同选择。用相同剪辑曲线和时段比较成片。
4. Android 测试使用单独的测试签名，密钥目录 scratch/test-sign 禁止提交，发布 APK 前校验签名。应用内的 API 密钥仅用于当次请求。不要将个人素材、项目、截图、API 凭据或模拟器镜像放入发布包。手机 0.5 的 24 fps 验收仅适用于旧版。

## Android 0.6 回归要点

1. 按 mobile/README.md 配置 SDK 与 NDK。修改 native/flow.cpp 后须重新编译两个 ABI。测试签名延续使用本机 scratch/test-sign。用 apksigner verify 校验最终 APK。
2. 运行 mobile/test/run.ps1 指向隔离设备。测试代码只模拟传输。实际联网测试需用户授权，先确认所选域名和图像开关。禁止记录密钥。使用已有 JSON 可离线复现方案。
3. 用竖屏与横屏短片分别测试首帧框选、跟踪释放、入出点、五点曲线、配乐高光、取消导出。Timeline 的高光为原片秒数，配乐偏移采用变速后的时刻。
4. 复核相册输出的旋转、尺寸、帧数、时间戳和音轨，并记录 RIFE 实际合成帧数。预览与导出分开验收。模拟器测试结果不能代表真机速度或稳定性。


## Android 0.7 预览回归

- Preview.build 顺序解码到已解除目录链接的临时文件。磁盘预算约 144 MiB。分析完成后只用缓存预览，导出从原片读。FrameTimes 必须保持微秒单位和显示顺序。
- 先测同一视频的默认防抖，再导入同一份方案，切到变速页并回到片头。用 adb shell dumpsys gfxinfo studio.aipoint.mobile reset 清统计，播放完整区间，读取 adb shell dumpsys gfxinfo studio.aipoint.mobile framestats。保留测试环境、界面帧数、主指标与分位数。不要把界面帧统计当作设备真实视频帧率。
- 回归拖动时间轴、预览放大与收起、跟踪框、原片切换、配乐预览、片尾停顿、切换素材、取消与完成导出。导出另用 ffprobe 验证恒定帧时间、画面尺寸与音轨。

## Windows 0.8 界面回归

分别以 1080×655、1320×720 和 1500×920 检查四个参数滑块、四个开关和开始分析按钮。用真实项目切换四种预览视图、宽屏与 Esc 恢复，检查素材切换、播放、曲线拖动和卡点。主界面用 Tk 与 OpenCV 绘制，保持弹窗、算法、项目格式与导出接口独立。

## Windows 0.9 局域网回归

先阅读 LAN.md。使用 python -m unittest discover，再用 --lan 测试独立打包的 EXE。验证网页上传、框选、60 fps 下载、停止并重新开启服务，以及 MCP 初始化、列出工具、取消和删除。打包时包含 web 静态资源、Waitress 及其许可。保留主入口的 freeze_support，避免启动处理子进程时弹出重复窗口。
服务只绑定选定网卡的私有 IPv4 地址。保留来源、子网、容量与参数检查。局域网不做配对，不允许指定主机路径、任意 URL 或访问主机大模型密钥。发布前排除真实视频、任务标识和本机地址。


## 0.10.2 剪辑回归与缓存清理

- 运行 test_boundary.py，检查标色片尾、半帧取样、音频入出点和逐帧轨迹。安卓用 FrameTimes.inCut 约束预览和导出，复测可变帧率、音频尾部和取消曲线手势。
- 每次迁移、构建或交付后，清理本轮创建的临时副本、测试代理和构建缓存。仅处理确认归属且已停止使用的缓存。先校验目标绝对路径、目录链接及交付文件的完整性，保留工程、原始素材、成片、模型、配置、签名、可复用依赖和旧安装。移动端构建脚本退出时自动回收当次 GUID 临时目录。

## 0.10.1 回归

- 用 test_editing.py 检查单条与批量导出条件，确认已裁掉帧和黑边外的点击对矩阵无影响。用两条素材重开 .apsbatch，核对参考帧、代理、轨迹、修正与当前素材。缺少任一原视频时不要替换正在编辑的项目。
- 手机裁剪统一通过 applyCut，在区间内跟踪并求解。检查切换主题、裁掉参考帧、缩小范围和恢复全片。窗口动画在 mobile/res 内定义，构建时由 aapt2 生成 R.java。Windows 新弹窗使用 desktop.popup，动画不得阻塞 Tk、视频解码或任务取消。检查系统禁用动画时可直接操作。
- 安装验证应使用未注册该版本的隔离目录和 --no-links。卸载后检查用户文件不变且临时助手被移除。installer/Cleanup.ps1 只处理本次临时文件，禁止使用通配清理。

## 0.10 维护要点

- subjects.py 与 mobile/src/Subjects.java 生成本地候选框。boxtrack.py 与 mobile/src/Product.java 管理框内特征、短时遮挡与尺寸。桌面跟踪表的前五列兼容旧工程，框选另有水平和垂直框尺寸比例。更新预览时保留五列数据的回退路径。安卓中心数组附加两个比例及质量值。
- 桌面主要操作在左右侧栏，检查 1080×655 和 1360×808、两个主题与两个页签。图标使用透明蒙版，安卓图标按钮按内容宽度居中。检查小框拒绝、双向追踪、切换素材、裁剪和回读工程。不得上传样片或用户配置。
- 运行 python -m unittest discover，然后执行 build.ps1、installer/build.ps1。安装版和便携版来自同一 ZIP。Android 的本机检查见 mobile/test/run.ps1。修改界面后运行浏览器回归，测试局域网主体候选、触摸取消与批量提交。

## 0.11.3 测试要点

- 运行 test_subject_motion、test_stabilize、test_boxtrack、test_advisor 和完整单测。检查切入切出、跨参考帧双向跟踪、包装顶面与瓶盖的区别、连续丢失和默认关闭画面发送。公开数据的比较方法见 [测试说明](docs/validation-0.11.3.md)。
- 安卓 JVM 测试需同时编译 Motion、Product 和 Lid。模拟器用 mobile/test/run.ps1 验证模拟 HTTPS，单独安装 APK 验证导出。保持同一测试签名，确认 APK 不含签名文件或本机配置。
- 使用精确帧时间作为 AI 分析的边界。不要从四位小数显示文本反推未编辑的帧号。模型服务和视觉剪辑分别验证，自动测试仅用模拟密钥。保留历史公开下载链接，等对应版本发布完成后再切换。

## 0.11.0 工程及跟踪回归

- 用公开标注序列运行 .venv\Scripts\python benchmark_tracking.py sample.avi groundtruth.txt，标注从视频第一帧开始，每行四个矩形值或八个四边形坐标，逗号分隔。默认检查前 105 帧。不要混用已截取的标注与整条视频。分组、误差和限制见 docs/validation-0.11.0.md。
- .aipoint 仅在 Windows 当前账户下回读。保留 .aps 和 .apsbatch 的兼容性，测试截断工程、缺失源文件和开关状态。不要外发原片、工程或带绝对路径的剪辑交换包。
- 用 test_delivery.py 检查不同裁剪、读缓存、独立导出、错误隔离、取消保留旧文件、静音和带声时间线。FFmpeg 可用预设由 formats.py 探测。测试交换格式要分别说明结构验证和目标软件导入验证。
