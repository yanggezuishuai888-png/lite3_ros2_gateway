# 源码核对与测试

## 两端版本

本次根据运行进程、安装目录符号链接、CMakeCache.txt 和安装配置，定位两端双目构建源。狗端正在运行的 sender 与对应安装路径的文件哈希相同。以下为整理前的对照。

| 核对项 | 结果 |
| --- | --- |
| 狗端常规 src 与拷出的副本 | 除运行缓存外一致。该版本有无线 RGB 配置，缺少双目实现。 |
| 狗端双目构建源与 PC 的 src/lite3_sensor_gateway | 排除 Python 缓存，仅 README.md 与 docs/usage.md 不同。C++、头文件、构建规则、启动文件和双目参数相同。 |
| 两端安装的双目 YAML 与仓库 | 一致。相机参数按实机 640×480、30 Hz，关闭软件同步和后台帧组线程。 |
| 狗端原启动脚本与 PC 留存脚本 | 一致，板端 IMU 校正头文件、补丁脚本和服务切换脚本也一致。 |

独立包保留双目构建源的 C++ 文件，补入旧工作区独有的 RGB 发送配置。新入口通过本仓库的安装目录选择配置，避免把不同厂商目录或历史构建路径写入常用命令。原机与独立版的运行差异见[部署说明](deployment.md)。

## 本次验证范围

- 在 PC Jazzy 上隔离构建通过。协议、时间映射、编解码、网关集成、时钟门控、源时间、双目集成共 7 项通过。双目测试使用本机模拟源和 UDP 回环，覆盖分片恢复、乱序和不完整图像对。
- 监测脚本 5 项测试及板端 IMU 时钟测试通过。隔离 PC 启动测试改用回环地址、独立端口和测试域，确认仅启动 Receiver，图像 QoS 为 Best Effort、Keep Last 4、Volatile。
- 狗端只读核对，未部署新工程，未在 Foxy 上重新编译，未验证新脚本下的真机无线性能与速度通道。此前原部署的接收频率不能代替本次新包的真机验收。

## 本地复测

PC 在完成构建后，从仓库根目录用新终端执行。测试域应与其他任务分开，使用默认 ROS 环境，不加载 PC 专用的固定域 XML。

```bash
source /opt/ros/jazzy/setup.bash
source install/local_setup.bash
ctest --test-dir build/lite3_sensor_gateway --output-on-failure
python3 -B -m unittest discover -s scripts/stereo_monitor
g++ -std=c++17 scripts/dog/imu_clock/test_board_imu_clock.cc -o build/test_board_imu_clock
./build/test_board_imu_clock
```

真机建议先核对两端图像话题与 QoS，按[面板说明](../scripts/stereo_monitor/README.md)测量 60 秒。分别报告完整对数、接收频率、P95 和最大间隔、跨机校时合格样本占比。校时无效时使用[同框实拍](../scripts/stereo_monitor/DEMO.md)评估显示延时。
