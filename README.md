# 温湿度与气压数据 MQTT 项目

## 第一阶段：检查原始数据

在本目录运行：

```powershell
py data_check.py
```

三份 `Temperature_Pressure_Humidity_IoTData/*.txt` 文件均为逐行 JSON；每行包含若干“时间戳 → 读数”记录。`data_check.py` 合并各行、跳过空字符串读数、按时间戳对齐三种读数，并报告数量、范围、空值及零值。原始数据保持不变。

## 第二阶段：本地 MQTT 收发

在工作目录安装依赖（只需一次）：

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

分别打开三个终端，并依次运行：

```powershell
# 终端 1：启动仅监听本机的 MQTT Broker
.\.venv\Scripts\amqtt.exe -c broker.yaml
```

```powershell
# 终端 2：订阅，收到 5 条后退出，并保存到 measurements.db
.\.venv\Scripts\python.exe subscriber.py --count 5
```

```powershell
# 终端 3：模拟发布 5 条历史记录
.\.venv\Scripts\python.exe publisher.py --limit 5
```

消息发布到 `iot/environment/readings`，包含时间戳、温度（°C）、相对湿度（%）和气压（hPa）。发布端默认只发 5 条，可用 `--limit 0` 发布全部记录。其他机器上的 Broker 可通过两端的 `--host` 和 `--port` 参数指定。当前 `broker.yaml` 只监听 `127.0.0.1`，用于本机演示。

## 后续实施顺序

1. 给已存储的数据做最新读数和历史曲线界面。
2. 添加历史趋势分析。
3. 准备演示、设计说明和成员分工材料。

原始文件中有空字符串读数，后续发布时应跳过或明确标记为缺失。温度 `0°C` 是可能有效的读数，不应直接删除。
