# Lite3 无线双目图传 · ROS 2 Foxy ↔ Jazzy

在机器狗上采集 RealSense D435i 左右红外图像，通过 Wi-Fi 发送到 PC。PC 发布 ROS 2 图像话题，并按源时间戳统计实际收齐的双目图像对。两端使用[同一个 C++ 包](src/lite3_sensor_gateway/README.md)，分别在各自的 ROS 2 环境编译。

```text
D435i  640×480 × 2，mono8，30 Hz
  ↓
Lite3 / Foxy / Domain 0    Sender   →  UDP 45003 图像、45001 遥测  →  Receiver    PC / Jazzy / Domain 74
  ↑                                                                           ↓
可选 command_receiver                ←  UDP 45005 速度命令         ←  可选 command_sender
                                                               左右红外图像 → PC 监测面板
```

[原机部署与独立版差异](docs/deployment.md) · [测量方法](scripts/stereo_monitor/README.md) · [视频演示与优化](scripts/stereo_monitor/DEMO.md) · [UDP 协议](src/lite3_sensor_gateway/docs/protocol.md) · [验证记录](docs/verification.md)

## 1. 主要优化

| 环节 | 处理方式 |
| --- | --- |
| 狗端采集 | 左右红外按相同源时间戳配对。图像回调单独分组，使用双线程执行器。 |
| 无线发送 | 原始双目约 147.46 Mbit/s。JPEG Q90 压缩，发送整形上限 40 Mbit/s。分组 XOR 校验可恢复每组一个缺失分片。 |
| PC 重组 | 先收齐图像对，再解码发布。优先处理最新完整对，减轻积压。过载时可能丢弃旧对。 |
| 统计 | Best Effort、Volatile、Keep Last 4。统计完整对频率、间隔 P95、最大间隔和未配对帧数。只在校时合格时估计源戳到 PC 收齐的延时。 |

## 2. 分别构建

PC 和狗端各复制一份完整仓库。仓库根目录就是 colcon 工作空间，勿把它放在已有同名包的工作空间下。以下命令都从仓库根目录执行。使用安装了 ROS 2、colcon、CycloneDDS 的新终端，避免加载旧版网关。

编译前按实际内网调整[狗端 sender.yaml](src/lite3_sensor_gateway/config/profiles/wireless-source-stereo-ir/sender.yaml) 和 [PC receiver.yaml](src/lite3_sensor_gateway/config/profiles/wireless-source-stereo-ir/receiver.yaml)。示例使用 PC 192.168.50.1、狗端 192.168.50.2。修改源码配置后需重新构建，运行时读取本工程 install 中的配置。

```bash
# 狗端用下面这一行
source /opt/ros/foxy/setup.bash
```

```bash
# PC 用下面这一行
source /opt/ros/jazzy/setup.bash
```

```bash
# 两端分别执行
sudo apt install libopencv-dev zlib1g-dev "ros-${ROS_DISTRO}-rmw-cyclonedds-cpp"
MAKEFLAGS=-j2 colcon build --packages-select lite3_sensor_gateway --cmake-args -DCMAKE_BUILD_TYPE=Release
sysctl net.core.rmem_max
```

本项目 CycloneDDS 配置申请 8 MiB 接收缓冲。狗端实机上限为 16 MiB，参见[示例](config/99-lite3-dds-rmem.conf)。工程不会自动修改系统参数。PC 另装面板依赖。

```bash
sudo apt install python3-pil python3-opencv python3-numpy fonts-noto-cjk
```

## 3. 双目演示

先用现有相机驱动开启左右红外 640×480、30 Hz，提供两个 image_rect_raw 和对应 camera_info。参考[原机相机参数](config/realsense-stereo-ir-30hz.yaml)。相机驱动须与 Sender 在同一狗端 ROS 域内。避免与现有网关同时占用相同端口。

**狗端终端**

```bash
bash scripts/dog/start_sensor_gateway.sh start --camera stereo-ir
```

**PC 终端一**

```bash
bash scripts/pc/run_receiver.sh --camera stereo-ir
```

**PC 终端二**

```bash
source scripts/environment.bash pc
ros2 topic info -v /lite3/camera/infra1/image_rect_raw
ros2 topic info -v /lite3/camera/infra2/image_rect_raw
python3 scripts/stereo_monitor/monitor.py --seconds 60
```

两个启动脚本默认仅开传感器链路，按 Ctrl+C 停止。狗端还订阅校正 IMU 和足式里程计。缺少校正 IMU 时没有该路数据，脚本不会自行切换底盘服务。可在两端启动参数后加 `--dry-run` 仅检查命令。双目 30 Hz 由相机决定，`--camera stereo-ir` 选择传输配置。

面板只读，默认在 `~/stereo-reports/` 下生成报告。附加 `--headless` 可关闭显示。30 Hz 表示平均约每 33.3 ms 收齐一对，图像传输延时需单独测量。

## 4. 原机兼容模式

原机还有速度命令链路，仅在两端额外指定 `--with-command` 时启用对应端。该模式可让 PC 速度指令驱动真机，先阅读[依赖与停用方式](docs/deployment.md)。双目视频展示不需要开启。仓库不含厂商驱动、底盘程序、个人录包、编译产物或账号信息。
