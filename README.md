# 知候气象站 · 环境数据发布订阅与分析

[需求、设计和软件使用说明书](项目说明书.html) 可下载后用浏览器打开或打印。另见 [答辩演示流程](演示流程.md)。

## Windows 免安装版

[下载仓库 ZIP](https://github.com/Elysiumgo/IoT_final/archive/refs/heads/main.zip) 并完整解压，打开 [Windows-x64](Windows-x64) 文件夹，双击 `ZhiHou.exe`。请保留同级 `_internal` 文件夹，单独下载 EXE 无法运行。浏览器会自动打开 [本机控制台](http://127.0.0.1:5050/)。先连接订阅，看到“已订阅”后再发布数据。

## 四角色自动验收

关闭占用 1883、15050、15051、15052 端口的程序。在安装了 64 位 Python 3.12 和 py 启动器的 Windows x64 上双击 [tools/Build-Windows.cmd](tools/Build-Windows.cmd)。仅运行免安装版无需 Python。

- 已有 `Windows-x64` 时，在临时目录运行四份独立副本，跳过已有数据库，不改动原程序和数据。
- 成品目录缺失时，在临时环境安装依赖、运行单元测试并构建。验收通过后才复制到目标目录。默认使用 pip 配置的源。离线时把与 [锁定版本](tools/requirements-win.txt) 对应的完整 Windows wheel 集放到 `tools/wheels/`。已存在但不完整的成品目录需先移走备份。
- 跨平台验收源码时，先按下文安装项目依赖，再用该环境执行 `python tools/prepare.py --source`。此模式不检测 Windows EXE。

脚本启动代理、发布端和两个独立接收端，重复发送同一批 20 条。预期两端各收到 40 条，各自库内保留 20 行。脚本还检查图表资源、8,203 组课程数据及六小时预测。出现 PASS 表示自动检查通过，界面和跨机通信仍需现场验证。

## 单机一键启动与分机部署

Windows 成品包需完整解压到可写目录，保留同级 _internal，双击 ZhiHou.exe。源码版在仓库根目录使用 Python 3.12 执行下列命令。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe station.py
```

默认同时启动本机代理和控制台。下文分开启动的方式与此二选一。若已有代理，请用 `station.py client`。用 Ctrl+C 退出。

局域网中仅代理机执行 `.\ZhiHou.exe broker --bind 192.168.1.20`，示例地址改为其本机实际 IPv4。发布机、订阅机和分析机各自执行 `.\ZhiHou.exe client`，三个页面均填写同一代理地址。订阅机与分析机各自先订阅相同主题，再让发布机发送。分析机读取本机的订阅入库数据。只在可信演示网络使用匿名代理，网页始终只监听本机。源码版将上述程序名替换为 `.\.venv\Scripts\python.exe station.py`。

若要自行构建 Windows x64 目录版，在上述环境中执行以下命令，目标目录已存在时请改用新的 `-Output` 目录。

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller==6.22.3
.\build.ps1
```

生成的程序位于 `dist\ZhiHou\`，分发时保留整个文件夹。

## 网页控制台快速启动

在仓库根目录运行以下 PowerShell 命令。已创建虚拟环境时可跳过第一行，更新代码后需重新安装依赖。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\amqtt.exe -c broker.yaml
```

保持 Broker 运行，在仓库根目录另开终端启动 Flask。

```powershell
.\.venv\Scripts\python.exe dashboard.py
```

打开 [知候环境监测台](http://127.0.0.1:5050/)。图表使用本地 Apache ECharts 5.6.0，许可及声明见 static/LICENSE 和 static/NOTICE。只看课程数据时可以单独启动 Flask。

1. 在“实时订阅”中连接 Broker，等页面显示“已订阅”。
2. 在“数据发布”中设置同一主机、端口与主题，选择日期、条数和速率后开始发布。速率控制消息间隔，实际吞吐还受确认耗时影响。暂停允许在途消息完成，继续从下一条发送。
3. 在“实时订阅”查看已写入条数和最近 60 条记录。发布进度只表示 Broker 已确认。订阅断线重连后请重放可能漏收的数据。
4. 在“数据分析”切换“课程数据”或“订阅入库”，点击指标卡切换曲线。入库数据读取本机 measurements.db，点击查询刷新。图表按小时平均，卡片统计所选日期内的原始记录。岭回归使用第 1、2、3、24 小时滞后读数和日周期特征，按时间划分训练与测试，和昨日同期基线比较。至少需要 48 个有完整特征的小时。建议回放 300 条以上或直接选择课程数据，查看单步预测、向后六小时递推和 Pearson 相关系数。

同一服务的浏览器标签页共享一组发布与订阅任务。关闭页面不会停止任务，结束演示时请在页面停止发布、断开订阅，再用 Ctrl+C 关闭两个终端。控制台仅绑定本机，默认 Broker 同样仅供本机演示。多机演示可在各机启动控制台，填写可达的同一局域网 Broker 地址。分析入库数据需在保存数据库的机器上运行。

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

等待终端 2 出现 `READY: subscribed to ...` 后，再启动发布端。该提示表示 Broker 已通过 SUBACK 确认订阅。`Connected. Waiting for subscription acknowledgement` 表示仍在等待。

```powershell
# 终端 3：模拟发布 5 条历史记录
.\.venv\Scripts\python.exe publisher.py --limit 5
```

消息发布到 `iot/environment/readings`，包含时间戳、温度（°C）、相对湿度（%）和气压（hPa）。发布端默认只发 5 条，可用 `--limit 0` 发布全部记录。其他机器上的 Broker 可通过两端的 `--host` 和 `--port` 参数指定。当前 `broker.yaml` 只监听 `127.0.0.1`，用于本机演示。

### 进度和全量回放

`Publish progress` 显示 Broker 已确认的条数、百分比、耗时和最后一个时间戳。`Storage progress` 显示订阅端本次成功提交到 SQLite 的消息条数、数据库总行数、无效消息数和耗时。默认在首条、每 100 条及达到目标时报告，`--progress-every 1` 可逐条显示进度，`--verbose` 可额外显示消息内容。

全量回放按以下顺序运行，在订阅端出现 `READY` 后启动发布端。

```powershell
# 订阅终端，8203 来自当前 data_check.py 的完整记录数
.\.venv\Scripts\python.exe subscriber.py --count 8203 --db measurements.db
```

```powershell
# 发布终端，零间隔回放全部完整记录
.\.venv\Scripts\python.exe publisher.py --limit 0 --interval 0
```

发布端的 `Replay complete` 表示 Broker 已确认本次所有消息。继续观察订阅端，直到出现 `Subscription complete`，确认入库目标达到。全量发布可能先结束，SQLite 会继续处理已收到的消息。

`--count` 按本次成功提交的消息计数，重复消息也计入。数据库以时间戳为主键，同一时间戳再次到达会更新对应读数，因此重复回放后数据库总行数可以保持相同。使用已有数据库时，应同时核对数据库行数和时间范围。`--count 0` 持续订阅，显示累计条数，通过 Ctrl+C 停止。

### 故障处理与接口约定

- 两端的 `--timeout` 默认为 10 秒。发布端用于连接确认及每条消息的 Broker 确认，订阅端用于首次连接和订阅确认。连接被拒绝、确认超时或数据库写入失败时返回退出码 1，并打印已完成条数。参数错误返回 2，Ctrl+C 返回 130。
- 订阅就绪后发生断线会自动重连并重新订阅，新的 SUBACK 到达后再次显示 `READY`。离线期间的数据需要在恢复后重放。建议重启订阅端后执行完整回放，再核对入库数据。
- 消息使用 JSON 对象，含 `timestamp`、`temperature`、`humidity`、`pressure`。时间戳格式为 `YYYY-MM-DDTHH:MM:SS`，读数支持有限数值及其字符串表示，0°C 有效。缺字段、非法 JSON、无效日期、布尔值、NaN 和 Infinity 会计入无效消息并跳过。
- 有效消息在 SQLite 事务提交后才发送 MQTT 确认。无效消息会记录并确认，便于后续消息继续处理。事务失败会退出并报告失败，已经提交的数据保留。
- 网页控制台和命令行共用读数校验、建表与写入逻辑。

### 回归验证

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

验证覆盖 SUBACK 就绪条件、确认超时、完整回放、重复时间戳、坏消息、数据库写入失败、Broker 重启和连接失败。测试自行启动本机 Broker，使用随机端口和临时数据库，并在结束后释放资源。

## 验证范围

自动化测试还覆盖时间筛选、常量序列、预测时序与历史缺口。Windows 目录版通过全量 8,203 条逐条核对、同机四进程双订阅测试以及 WSL Ubuntu 到 Windows 虚拟网络的 MQTT 收发测试。实际教室网络仍需现场核对可达性。
