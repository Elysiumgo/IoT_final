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

## 第三阶段：历史数据看板

订阅端写入 `measurements.db` 后，另开一个终端运行：

```powershell
.\.venv\Scripts\python.exe dashboard.py
```

浏览器打开 `http://127.0.0.1:8000/`。页面显示最新读数、三条历史曲线、所选时段的平均值、最小值、最大值、首尾变化和温湿度相关系数。可切换数据末尾 24 小时、7 天、30 天或全部数据，每 5 秒自动刷新。`--db` 可指定数据库，`--port` 可修改页面端口。统计使用全部所选记录，曲线最多绘制约 600 个抽样点。页面只在本机开放；数据库为空时会显示操作提示。

若想看到完整曲线，按前述“全量回放”运行订阅端和发布端，待 `Subscription complete` 后刷新页面。

### 故障处理与接口约定

- 两端的 `--timeout` 默认为 10 秒。发布端用于连接确认及每条消息的 Broker 确认，订阅端用于首次连接和订阅确认。连接被拒绝、确认超时或数据库写入失败时返回退出码 1，并打印已完成条数。参数错误返回 2，Ctrl+C 返回 130。
- 订阅就绪后发生断线会自动重连并重新订阅，新的 SUBACK 到达后再次显示 `READY`。离线期间的数据需要在恢复后重放。建议重启订阅端后执行完整回放，再核对入库数据。
- 消息使用 JSON 对象，含 `timestamp`、`temperature`、`humidity`、`pressure`。时间戳格式为 `YYYY-MM-DDTHH:MM:SS`，读数支持有限数值及其字符串表示，0°C 有效。缺字段、非法 JSON、无效日期、布尔值、NaN 和 Infinity 会计入无效消息并跳过。
- 有效消息在 SQLite 事务提交后才发送 MQTT 确认。无效消息会记录并确认，便于后续消息继续处理。事务失败会退出并报告失败，已经提交的数据保留。
- 后续页面可以调用现有命令行入口。Broker 地址、回放范围、速率、数据库路径和进度频率均通过参数传入。

### 回归验证

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

验证覆盖 SUBACK 就绪条件、确认超时、完整回放、重复时间戳、坏消息、数据库写入失败、Broker 重启和连接失败。测试自行启动本机 Broker，使用随机端口和临时数据库，并在结束后释放资源。

## 后续实施顺序

1. 为发布端、订阅端添加操作控件，展示已有的就绪状态和进度。
2. 在现有统计上增加预测曲线与历史曲线的比较。
3. 完成局域网联调，准备演示、设计说明和成员分工材料。

原始文件中有空字符串读数，后续发布时应跳过或明确标记为缺失。温度 `0°C` 是可能有效的读数，不应直接删除。
