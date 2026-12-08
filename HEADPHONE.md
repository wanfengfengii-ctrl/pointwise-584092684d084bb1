# 工艺馆耳机试点

## 本站动作

沿用 README 中的 `play.console.run_site_action` 和 JSON 命令。已装好版本 2 的发行后，在 `start` 请求传入 `{"session":"H","release_id":"R","output":"verified"}` 开试点，返回原有听程对象。本站库为 `desk.sqlite` 时，专用设备库为同目录下的 `desk.sqlite.headphone.sqlite`。一个本站库只接这一副试点耳机。同一时刻只允许一条未完程的试点听程。为版本 1 发行开试点或在耳机已有在办听程时再开试点，均沿用本站拒办方式。普通听程仍按原方式开展。

试点 `advance` 未核实当前段全数出声时返回 `{"status":"pending"}`，耳机暂不可读时亦如此。此期间原游标保持在当前段，不能提前选择或封存。整段核实后返回原 `played` 对象和一条整段 `emission`。等待选择和已经完程时沿用原 `waiting` 和 `completed` 回包。试点的 `status` 在原 `session`、`emissions` 之外返回整数 `verified_prefix_frames`，表示当前段已核实的连续实出帧数。没有待核段时为 0。端口不可读时仍可读本站最后核实的进度，查进度不会触发出声。

## 出声覆盖与查档

试点封存保留原完程字段，增加 `coverage` 数组，先按整段实播的 `seq` 排列，同一段内按 `device_start` 排列。每项包含 `seq`、`position`、`generation`、`device_start`、`device_end` 和 `source`。设备帧区间从耳机累计计数取绝对位置，采用半开区间，首帧的下标等于此次出声前的 `played`。同段同代中相邻的覆盖可以合并。录音的 `source` 为 `{recording,start,end}`，使用对应的原件半开帧区间。静音的 `source` 为 `{"silence":true,"frames":2}`，其中 2 是这个覆盖项的帧数，静音也保留其设备区间。

若木版开场 `W.open` 是 `E0[1,4)`，从设备计数 100 开始，第 1 代响了 11 后掉电，第 2 代接着响 12、13，则该段只有一条整段实播。它的 `coverage` 包含下列两项。

```json
[
  {"seq":1,"position":"W.open","generation":1,"device_start":100,"device_end":101,"source":{"recording":"E0","start":1,"end":2}},
  {"seq":1,"position":"W.open","generation":2,"device_start":101,"device_end":103,"source":{"recording":"E0","start":2,"end":4}}
]
```

完整听程的实出和冻结样本、原件出处均须相符。覆盖重叠、欠缺或错配时沿用出处不符的拒封方式，保留原查档状态。封存后 `close` 或 `lookup` 按原号返回同一个已固定档案。普通听程、旧格式发行及旧档沿用原结果字段和读回方式。

## 耳机设备接口

`play.headphone.HeadphonePort(path)` 打开独立设备库。它是本站试点可用的设备接口。每次观测由三个整数构成。

- `generation` 是当前代号。掉电或停队后开始新一代。
- `played` 是跨代保留的实际输出帧计数，包含实际输出的静音帧。
- `tail` 是当前已接纳队列的末端位置，等于 `played` 加尚未出声的队列帧数。

`read()` 读取 `Observation(generation, played, tail)`。`enqueue(generation, tail, pcm)` 在代号和当时的队尾均吻合时原子接纳非空 16 位小端 PCM，返回接纳后的观测。耳机按接纳内容依次输出。`fence(generation)` 在代号吻合时原子弃掉当时还未出声的队列并进入新一代，返回操作生效时的观测。代号或发送所用队尾失配时抛出 `StaleCommand`，命令不生效。链路不可用时抛出 `PortUnavailable`。`ReplyLost` 是它的子类，表示送件结果未知，命令可能已接纳或尚在路上。没有历史代的首执、终止清单或逐帧查回接口。

`HeadphoneBench(path, initial_played=0)` 是本地测试台，可创建或重开独立设备库。`consume(n)` 让设备自己输出至多 n 个队首帧，本站停机或链路不可读时照样可用。`power_cycle()` 丢掉剩余队列并换代。`set_online(False)` 暂停本站读写端口，`set_online(True)` 恢复。`lose_reply()` 令下次匹配的送件接纳后失答。`delay_send()` 令下次匹配的送件失答并留到 `deliver_delayed()` 时才投递，该调用返回迟件是否被接纳。`output()` 供测试台独立观察物理输出，按出声顺序返回 `(代号, 设备帧下标, 样本值)`。

`.pointwise-runtime.json` 保留现有运行入口。`python3 -B check_project.py` 同时发现馆务原回归和设备端口回归。`python3 -B -m play.console demo` 演示从源站领取、关闭源站到本站分支播放和查档的原完整链路。
