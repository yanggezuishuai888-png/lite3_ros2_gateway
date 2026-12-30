# 原机部署与独立工程

## 1. 原机启动时实际加载的内容

下面是原部署的操作记录。已有服务和网关正常时无需重复执行。新部署直接使用[独立工程入口](../README.md)。

| 原机入口 | 实际行为 |
| --- | --- |
| 狗端 `switch_transfer.sh enable` | 在 /run 下临时覆盖 transfer_ros2.service 的底盘转发程序，重启服务，等待 /imu/data_corrected 就绪。重启机器后临时覆盖失效。 |
| 狗端 `start_sensor_gateway.sh start --camera stereo-ir` | 检查 wireless-source、校正 IMU 和服务。加载 build/stereo-ir-current，启动 sender 和 command_receiver。相机服务独立运行。 |
| PC `run_receiver.sh --camera stereo-ir` | 加载 PC 本地环境与 build/stereo-ir-current，启动 receiver 和 command_sender。 |
| 两端的图像审计 | 原机脚本默认打开退出时写入 CSV 的打点。独立版可在启动命令前加 `LITE3_IMAGE_AUDIT=1`，写入本工程 log/image-audit。 |

原机狗端命令如下。先查状态，仅当未启用且需要校正 IMU 时，在机器狗静止、已停止运动任务和网关的条件下执行 enable。重复 enable 会因覆盖文件已存在而退出。

```bash
trial="$HOME/workspace/lite3-imu-trace.Dmx0DG"
sudo bash "$trial/switch_transfer.sh" status
# 确认尚未启用且已具备切换条件后，才单独执行以下命令
# sudo bash "$trial/switch_transfer.sh" enable
bash "$HOME/workspace/lite3_ws/scripts/start_sensor_gateway.sh" start --camera stereo-ir
```

原机 PC 命令如下。

```bash
bash "$HOME/ros2_ws/scripts/run_receiver.sh" --camera stereo-ir
```

原部署两端均读 /etc/lite3/time-mode，双目为 wireless-source。两端的 build/stereo-ir-current 各自指向隔离安装目录。狗端实际构建源为 lite3-imu-trace.Dmx0DG/gateway-src/lite3_sensor_gateway，默认工作区的 src 副本缺少双目实现。原速度 YAML 来自两端常规工作区 config/profiles/wireless-source，图像 YAML 来自各自隔离安装目录的 wireless-source-stereo-ir。PC 固定本地回环 DDS，跨机器由 UDP 网关通信。

## 2. 新工程的区别

新脚本定位仓库自己的 install，固定使用无线双目配置。无需创建原机符号链接或时间模式文件。脚本只支持前台启动和 Ctrl+C 退出，不包含旧部署的 PID 管理、PTP 切换与设备服务安装。需要重启前，确认原来的发送器、接收器及速度节点均已停止。不要在同一台主机重复运行两份网关。

| 主机 | ROS 环境 | 图像 | 可选命令 |
| --- | --- | --- | --- |
| 狗端 | Foxy、Domain 0、CycloneDDS | 读取 /camera/infra1/image_rect_raw 和 /camera/infra2/image_rect_raw | command_receiver 发布 /cmd_vel |
| PC | Jazzy、Domain 74、CycloneDDS | 发布 /lite3/camera/infra1/image_rect_raw 和 /lite3/camera/infra2/image_rect_raw | command_sender 订阅 /cmd_vel |

两端默认不开速度通道。复现原机联启时，在两个启动命令末尾各加 `--with-command`。仅在可信内网使用，校对 [command_sender.yaml](../src/lite3_sensor_gateway/config/profiles/wireless-source/command_sender.yaml) 和 [command_receiver.yaml](../src/lite3_sensor_gateway/config/profiles/wireless-source/command_receiver.yaml) 的 IP 和端口。确认无其他速度发布者、机器狗已停止运动并可随时接管。狗端联启模式检查原机 IMU 覆盖文件和服务状态。脚本本身不下发运动指令，已存在的速度发布者可能立即发出控制命令。

```bash
# 只预览联启命令，下面两行均不会启动设备
bash scripts/dog/start_sensor_gateway.sh start --camera stereo-ir --with-command --dry-run
bash scripts/pc/run_receiver.sh --camera stereo-ir --with-command --dry-run
```

## 3. 可选的 Lite3 板端 IMU 校时

[switch_transfer.sh](../scripts/dog/imu_clock/switch_transfer.sh) 依赖同目录 transfer-build/jetson2motion 和原机厂商安装路径。只复制脚本无法启用。它校正 IMU 时间，不设置相机帧率，也不能替代狗端和 PC 的跨机校时。

已有可用原机部署时优先复用。重新构建需要自行提供匹配版本的厂商 transfer 源码和已安装依赖。以下命令只处理新的隔离副本，在狗端仓库根目录执行。补丁若找不到对应源码位置会退出，需先核对厂商版本。

```bash
(
  set -e
  root="$PWD"
  cd scripts/dog/imu_clock
  test ! -e transfer
  cp -a "$HOME/lite_cog_ros2/transfer/src/transfer" transfer
  python3 patch_transfer.py transfer "$root/src/lite3_sensor_gateway/include/lite3_sensor_gateway/imu_trace.hpp"
  source /opt/ros/foxy/setup.bash
  source "$HOME/lite_cog_ros2/transfer/install/local_setup.bash"
  cmake -S transfer -B transfer-build -DCMAKE_BUILD_TYPE=Release
  cmake --build transfer-build --target jetson2motion -j2
)
```

切换脚本仅适配原机的 /home/ysc 和 systemd 布局。执行前检查硬编码路径、目标服务和本机部署。仅在静止且停止网关时手动启用或回滚。下面列出操作入口，按需单独使用。enable、disable 均会重启底盘转发服务。

```bash
sudo bash scripts/dog/imu_clock/switch_transfer.sh status
# 首次切换
# sudo bash scripts/dog/imu_clock/switch_transfer.sh enable
# 恢复厂商转发服务
# sudo bash scripts/dog/imu_clock/switch_transfer.sh disable
```

仅演示双目时可跳过本节。打包开源时排除厂商 transfer 副本和构建目录。
