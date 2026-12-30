# lite3_sensor_gateway

同一份 C++17 源码在狗端和 PC 分别构建。两端都包含传感器和速度命令程序。传感器使用 UDP 45001 和 45003，速度命令使用独立的 45005。无线模式依赖可信内网。

| 路径 | 内容 |
| --- | --- |
| [src/sender.cpp](src/sender.cpp) | 狗端图像配对、编码和发送 |
| [src/receiver.cpp](src/receiver.cpp) | PC 分片重组、解码和发布 |
| [docs/protocol.md](docs/protocol.md) | UDP 格式和校验 |
| [config/profiles/wireless-source-stereo-ir](config/profiles/wireless-source-stereo-ir) | 双目传输配置 |
| [config/profiles/wireless-source](config/profiles/wireless-source) | 通用无线配置和速度通道 |
| [config/profiles/wireless-source-rgb](config/profiles/wireless-source-rgb) | 另保留狗端历史单 RGB 参数，未纳入双目测试 |
| [test/run_stereo_integration.py](test/run_stereo_integration.py) | 双目回环集成测试 |

双目请使用仓库根目录的脚本。直接运行 sender.launch.py 会同时启动命令接收端，且默认参数文件面向其他相机模式。
