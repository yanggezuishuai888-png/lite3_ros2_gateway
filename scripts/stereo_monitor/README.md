# Lite3 双目红外 ｜ PC 收图实测

测量点位于 PC 的 ROS 2 订阅回调，已经经过狗端配对、JPEG 压缩、UDP 传输、PC 重组解码和 ROS 发布。面板不启动相机、不发送速度，也不需要 LightNav 或 API Key。

## 现场测量

PC 需要 ROS 2 Jazzy、rclpy、sensor_msgs 和 diagnostic_msgs。显示图形另需 `python3-pil python3-numpy python3-opencv fonts-noto-cjk`。在已加载 PC 环境的终端执行，当前目录为包含本文件的目录。

```bash
ros2 topic info -v /lite3/camera/infra1/image_rect_raw
ros2 topic info -v /lite3/camera/infra2/image_rect_raw
python3 monitor.py --seconds 60
```

确认两个话题的发布者都是目标 Receiver，避免混入相同话题的 bag 播放器。采用 Best Effort、Volatile、Keep Last 4，订阅两路 mono8 图像。首对图像用于预热，之后按 PC 单调时钟连续测量 60 秒。顶部每路频率为各自去重后的帧数除以经过时间。右侧显示累计配对频率以及近 3 秒配对频率。断流时计时继续，配对频率会下降。

- 测量结束自动保存报告，结果窗口按任意键退出。测试中按 Q 或 Esc 提前退出不生成完整报告。
- 运行 `python3 monitor.py --seconds 60 --headless` 可关闭画面和截图，作为录屏、渲染负载的对照。比较时保持相机、距离和网络配置相同。
- 默认写入 `~/stereo-reports/日期-时间/`，可用 `--out` 指定新目录。`panel.png` 含现场相机画面，对外发布前检查人脸、门牌等信息。
- 本节点只订阅 ROS 图像和网关诊断，无法仅凭话题区分真机和 rosbag 播放。若演示录包，请用下方 MCAP 模式并清楚标注来源。

## 延时实测

- **源戳到 PC 收齐**。面板订阅 `/lite3/gateway/status`。本项目用狗端系统时间标记图像，PC 只在网关报告源时间与跨机映射均有效、相机保留源戳、时钟估计边界不超过 5 ms、诊断未过期时统计。按后一眼的 PC 系统时间减去「图像源戳 + peer_offset_ns」估计延时。偏移方向为 PC 减狗端。时钟探测受上下行不对称影响，驱动源戳也可能与真实曝光有偏差。
- `source_to_pair` 给出有效样本数、中位数和 P95。面板仅汇总合格样本，现场读数失效时隐藏，结束时保留合格子集并显示覆盖数。覆盖率低时勿用子集代表全程。MCAP 模式的终点为录包时间，实时模式终点为订阅回调。该指标包含成像链路内的处理和传输，不含面板渲染。
- 看到“暂无可信时延”时运行 `ros2 topic echo /lite3/gateway/status --once`，查看 `source_time_valid`、`clock_mapping_valid`、`camera_timestamp_policy` 和 `peer_bound_ns`。仅有 `time_valid=true` 不能保证跨机可比。请先检查两端时间同步和探测链路，或直接采用[同框实拍](DEMO.md)。
- `events.csv` 的 `pc_time_ns` 用于间隔统计，实时模式为单调时钟。跨机计算另用 `pc_wall_ns`，只在收齐且通过校时检查的那一行填写时延、偏移和边界。不可直接拿单调时钟减图像时间戳。

## 历史录包

需安装 `ros-jazzy-rosbag2-py ros-jazzy-rosbag2-storage-mcap python3-yaml`。传入包含 metadata.yaml 的 MCAP 目录，无需运行 ros2 bag play。

```bash
python3 monitor.py --bag "$HOME/bag/binocular_30hz_20261208-114824"
python3 -B -m unittest -v test_monitor
```

离线统计使用**整包时长**和 PC 录包记录时间，结果图显示最后一对画面。整包包含其他话题的前后空白时段时，整包平均值可能偏低。屏幕刷新率、读取文件的速度和视频导出帧率均不参与计算。

## 数据口径

- 同一眼的相同源时间戳仅计一次，左右 `header.stamp` 精确相同才计为一对。配对完成时刻取两眼中较晚的到达时间。未配对单帧可能来自测量窗口边界。
- `summary.json` 的 `pair_hz` 是完整对数除以测量秒数。`paired_source_hz` 按已收到的不同源时间戳计算，不能单独证明相机端零丢帧。
- `pair_arrival_gap` 是 PC 上相邻完整对的间隔，P95 表示至少 95% 的间隔不超过该值。统计已完成的相邻对，最后一次收图后到窗口结束的等待另见 `last_pair_age_ms`。无新帧时不能只看 P95。
- `events.csv` 逐条记录 PC 时间、左右标记、图像源时间和校验状态。使用整数读取纳秒时间戳。按每个源时间戳各取左右第一条有效记录即可独立复核。两端未校时时不要直接相减计算单程延迟。
- 网关优先成对发布，整对丢失仍可能得到 0 张未配对。要定位丢失位置，需要同时核对狗端源帧、Sender 发送计数和 PC 网关的配对、覆盖、FEC 恢复记录。
