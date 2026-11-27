# BOT STUDIO · 浅墨殇影

Zoffline 机器人离线可视化编辑器 —— 直接读写 `storage\bots\ghosts\*.bin`（826 个 Ghost），
支持曲线编辑、批量处理、车手名单（`bot_teams.txt`）、Zwift 风格车库装备图形化。

- **双主题**：暗色 / 明亮 / 跟随系统（明亮配色取自 Zwift 官网：白底 + 浅灰分区 + 橙色主色）
- **全离线**：装备图、国旗、ID↔名称全部从本地 Zwift 客户端解码，不联网
- **数据安全**：`.bin` 解析→回写字节级一致，每次改写自动留 `.bak`

![主界面 · 暗色](docs/screenshots/01-main.png)

![主界面 · 明亮](docs/screenshots/07-main-light.png)

---

## 1. 启动

双击本目录下的 **`启动机器人编辑器.bat`**。

脚本依次在 `%LOCALAPPDATA%\Programs\Python\Python3xx` 里探测（3.12 → 3.13 → 3.14 → 3.15 → 3.11 → 3.10），
只选**同时能 `import tkinter` 和 `from PIL import Image`** 的那个；若找到的只有 tk 没有 Pillow，
会自动 `pip install pillow`（清华源）；全失败才报错停下。

程序经 `_launch.py` 启动壳运行：先做依赖预检，启动异常会写 `_bot_studio_error.log`
**并弹窗显示 traceback**，不会再出现「双击了但什么都没发生」。
车库窗口构建失败写 `_garage_error.log`；缺 Pillow 时弹中文安装指引。

默认数据目录是 `..\storage`（标题栏右侧橙色块是识别到的机器人数量，通常 826）。
换目录点「选择目录」，路径记在 `%LOCALAPPDATA%\BotStudio\config.json`。

---

## 2. 界面分区

- **顶部条**：Z 标 + `BOT STUDIO` +「浅墨殇影」徽章（浅桃底橙字圆角小牌）；
  右侧：选择目录 / 重新扫描 F5 / 保存当前 / 保存全部 / **主题：明亮**；最右是机器人计数。
- **左栏 · 机器人列表**：搜索 +「世界」「路线」筛选；表头点击排序
  （文件 / 点数 / 时长 / 均功率 / 峰值 / 均速 / 爬升 / 断档）。
  **黄色行** = 有未保存改动，**红色行** = 点数 < 200（短机器人）。
- **右上 · 曲线区**：上部 72% 功率（橙色面积 + 描边）叠速度（青线），下部 28% 海拔（绿）。
  鼠标悬停出十字线与数值浮窗；按住拖动框选区间，所有编辑只作用于框选段。
- **右下 · 四个标签页**：曲线编辑 / 批量处理 / 车手名单 bot.txt / 设置·工具。
- **底部状态栏**：扫描进度、匹配数量、保存结果。

---

## 3. 主题（明亮 / 暗色 / 跟随系统）

![主界面 · 明亮 · 曲线](docs/screenshots/07-main-light.png)

顶部「**主题：明亮 / 暗色 / 跟随系统**」按钮点一下按 `跟随系统 → 明亮 → 暗色` 循环，即时换色整窗（含车库新开窗口）。

| 模式 | 说明 |
| --- | --- |
| 跟随系统 | 启动时读 Windows「应用浅色」设置，之后每 4 秒轮询，系统切深浅色界面自动跟着变 |
| 明亮 | 白底 `#f1f3f6` + 白面板 + 橙色 `#fc4c02` 主色，贴近 Zwift 官网风格 |
| 暗色 | 原配色不变（`#080b0f` 底 / `#11161d` 面板 / 橙青高亮） |

- 选择持久化在 `%LOCALAPPDATA%\BotStudio\config.json` 的 `theme` 键（`system` / `light` / `dark`）。
- 换主题会**重建界面并保留现场**：当前筛选、世界 / 路线、标签页、选中的机器人、名单表与未保存标记都会恢复。
- 曲线画布背景、网格、轴线、悬浮框也一起换色（暗色 `#0a0e13` / 明亮 `#ffffff`）。
- 车库窗口配色同步主题；已打开的车库窗口重开一次生效。
- 调色板集中在 `studio_theme.py`（`DARK` / `LIGHT` 两套 + `system_is_light()` + `apply_palette()`），改色只改这一处。

![车库 · 明亮](docs/screenshots/08-garage-light.png)

---

## 4. 曲线编辑

| 控件 | 作用 |
| --- | --- |
| 功率 × 倍率 + 应用 | 区间内 `power` 整体乘系数（1.25 = 变强 25%） |
| 目标均功率 W + 应用 | 反推系数，让区间平均功率正好等于输入值 |
| 平滑窗口 点 + 平滑 | 滑动平均，抹掉功率毛刺 |
| 功率上限 W + 限幅 | 超过上限的功率削平 |
| 显示速度 × 倍率 + 应用 | 只改仪表显示速度 |
| 目标均速 km/h + 应用 | 按目标均速反推系数 |
| **实际移动速度 × 倍率 + 重采样** | **决定机器人在路上跑多快**：按新密度抽稀 / 加密记录点 |
| 截取选区 / 删除选区 | 只保留 / 去掉框选段 |
| 撤销修改 / 从磁盘重载 | 丢弃内存改动 / 重新读盘重画 |
| 导出 CSV / 另存 .bin | 导出数据 / 另存副本，不动原文件 |

**为什么「实际移动速度」要重采样？** 服务端 `standalone.py` 里 `bot_update_freq = 3`，
`play_bots()` 每 3 秒把 `bot.position += 1` 取 `route.states[position]`，**不看时间字段**。
所以机器人快慢只取决于「记录点有多密」：抽稀一半跑快一倍，加密一倍跑慢一半。
`speed` 字段只是仪表上显示的数字。

---

## 5. 批量处理

1. 上半部设筛选：点数 <、时长 <、均功率 >、均速 >、爬升 >、断档 ≥（空着 = 不限）。
2. 点「预览匹配」，下方明细表列出命中文件（最多 400 行，点一行跳到左侧并画曲线）。
3. 下半部选操作：功率缩放 / 目标功率 / 平滑 / 限幅 / 重采样，
   「不限于筛选结果」决定只处理匹配项还是全部。
4. 附加动作：「导出匹配汇总 CSV」「移到回收目录」。

⚠ 批量操作**直接写盘**（每文件首次改写自动生成 `.bak`），不逐条确认。先预览数量再动手。

---

## 6. 车手名单（bot.txt / bot_teams.txt）

![车手名单页](docs/screenshots/02-riders.png)

- 顶部：`文件名 · 人数`、**加载名单… / 默认名单 / 重新加载 / 覆盖保存 / 保存名单… / 导出 JSON**。
- 表格列：国家（旗帜 + ISO）/ # / 性别 / 名 / 姓·队 / 骑行服 / 车架。
  **单击任意单元格原地编辑**，性别点一下在男/女之间切换。
- 右侧详情卡：国旗徽章 + 姓名 + 名 / 姓 / 国家 / 骑行服 / 车架 / 前轮 / 后轮 / 性别，
  底部橙色「车库 · 装备图形」直接跳去装装备。
- 批量条：+添加 / 复制 / 删除 / 队名后缀 / 国家 · 地区 ▾ / 统一 / 取选中行装备。
- 有改动时标题旁「● 未保存」；不保存不碰磁盘。

### 加载与保存位置（可选）

- **加载名单…**：文件对话框默认定位 `storage\bot_teams.txt`，可切任意目录选
  `bot.txt` / `bot_teams.txt` / `.json`；载入后左上显示 `文件名 · 人数`。
- 选过的路径记在 `tools\.studio_prefs.json`，下次启动自动加载。
- **默认名单**：一键切回 `storage` 下的默认名单。
- **保存名单…**：弹保存对话框**自己选目录和文件名**，保存后该文件成为当前名单（并记进 prefs）；
  覆盖已有文件时首次先留 `.bak`。
- **覆盖保存**：直接写回当前名单文件，不弹框。
- 名单 JSON 支持 `{"riders":[...]}` 与纯数组 `[...]` 两种格式。

---

## 7. 国家 / 地区 · 旗帜列表选择

![国家选择面板](docs/screenshots/03-country.png)

工具栏 **国家 / 地区 ▾** → Zwift 同款面板：旗帜 + 英文国名 + ISO + 国家码，共 112 项，
可输入关键词过滤（国名、ISO、代码都能搜），点一行即写入。

- 选中若干行 → 只改这些；不选行 → 改全部。
- 右侧详情卡的国家是可点按钮（显示 `SI / 705 ▾`），点它只改当前这位。
- 国旗读客户端 `assets\UI\flags\flags.wad` 导出（107 面，42×21），离线可用。

---

## 8. 车库 · 装备图形化

「车手名单」页 → **车库 · 装备图形**。

![车库 · 车架](docs/screenshots/04-garage-frame.png)

![车库 · 车衣](docs/screenshots/05-garage-jersey.png)

![车库 · 轮组](docs/screenshots/06-garage-wheel.png)

- 左侧 7 分类：车架 / 轮组 / 车衣 / 头盔 / 眼镜 / 鞋子 / 袜子。
- 中间卡片网格（浅灰卡 + 名称条 + 橙色选中框 + 绿勾，与 Zwift 车库一致），
  每页 120 件，`‹ 1/2 ›` 翻页，可搜索品牌或型号，可勾「只看有图」。
- 右侧 **装配预览**：选中装备大图（640×512 解码）+ 该车手 7 个槽位的装配清单，
  点卡片或点清单行都能切分类。
- 底部橙色 **应用到车手** → 写入当前车手对应字段（`bike_frame` / `bike_wheel_front` +
  `bike_wheel_rear` / `ride_jersey` / `ride_helmet_type` / `glasses_type` /
  `ride_shoes_type` / `ride_socks_type`），回名单页「保存名单」落盘。

### 图形从哪来（全离线）

1. `assets\...\*.wad` 里的 `UI/WhiteOrangeTheme/JerseyIcons`、`Customization` 缩略图；
2. `data\UI\WhiteOrangeTheme\Customization\{Frames,Wheels,Hats,Helmets,Glasses,Shoes,Gloves,BodyTypes}`
   下已解包的 `.ztx`（`ZHR` 头 + zlib → tgax → DXT1/DXT5 解码）；
3. 装备 ID ↔ 名称来自离线 `GameDictionary.xml`。

tgax 头第 1 个 u16 是「DXT 数据前还有多少字节要跳过」：多数为 0，少数（如
`Wheel_BlackIncThreeZero2026`、`Wheel_Cadex4SpokeDisc65`、`Frame_CannondaleSuperSixEvo2026`）
是 14，不跳过会解成彩色噪声——已按该字段跳过。改了 `zwift_assets.py` 的解码逻辑后，
清掉 `tools\gear_cache\*.png` 才会重新解码。

### 自动扫描客户端

打开车库时后台自动定位 Zwift 根目录：`ZWIFT_ROOT` 环境变量 → `C/D/E/F…:\Zwift`、
`\Games\Zwift`、`\Program Files\Zwift`，要求同时存在 `assets` 与 `data`。

扫描后记录资源指纹（路径 + wad 数量 + ztx 数量）：指纹一致直接用缓存（秒开）；
客户端升级或换盘后自动重建索引（约 30 秒，带进度小窗，不卡界面）。
强制重建：删 `tools\gear_cache\asset_index_v2.json` 与同名 `_meta.json`。

### 覆盖率（客户端只提供这么多位图）

| 分类 | 全库 | 有图 |
| --- | --- | --- |
| 车架 | 176 | 135 |
| 轮组 | 186 | 179 |
| 车衣 | 1341 | 1296 |
| 头盔 | 181 | 168 |
| 眼镜 | 41 | 40 |
| 鞋子 | 34 | 26 |
| 袜子 | 141 | 137 |

没有位图的装备显示分类剪影 +「无客户端位图」——Zwift 里这类装备是 3D 实时渲染，
客户端没存整件位图，「人物骑整车」的成品图同理不存在。

---

## 9. 读写客户端存档 profile.bin

车库右上角两个按钮对接 protobuf 档 `PlayerProfile`（每个车手一个 `profile.bin`）：

- **读取客户端档**：默认打开 `storage\robopacers\`，解出车架 / 前后轮 / 车衣 / 头盔 /
  眼镜 / 鞋子 / 袜子 / 手套灌进装配清单，卡片选中框跟着跳，标题变「某某 · 客户端档」。
- **写入客户端档**：解析原档 → **只改装备字段** → 序列化回去；姓名 / ID / 体重 / FTP /
  成就原样保留，首次写生成 `.bak`。

字段对照（`protobuf/profile.proto`）：`bike_frame=24`、`bike_wheel_front=22`、
`bike_wheel_rear=23`、`bike_frame_colour=27`、`ride_jersey=20`、`ride_helmet_type=15`、
`glasses_type=16`、`ride_shoes_type=17`、`ride_socks_type=18`、`ride_gloves=19`。

实测：读 `storage\robopacers\A - 14.0 KMH...\profile.bin` → Alton Able / Zwift Carbon；
写回后字段全对、姓名与 ID 未变、生成 `.bak`。

---

## 10. 设置 · 工具

- **机器人倍数**：读写 `enable_bots.txt`（1~100），「关闭机器人」写 0。
- **体检**：扫过短（< 200 点）/ 断档（相邻点 worldTime 差 > 4.2 s），结果打在输出框；
  「清理过短」是移到回收目录而不是删。
- **备份 storage**：整目录打包。

---

## 11. 数据安全

- `.bin` 实际是 `udp_node_msgs.Ghost`：外层 `player_id` + `states`，每个 `PlayerState`
  40 来个字段（worldTime / roadTime / speed / power / roadPosition / cadence /
  heartrate / heading / lean / climbing / x,y,z / route …）。
- 程序把**所有字段按原顺序、原 wire 类型解析并原样写回**，只对 `power`、`climbing`、
  `time` 三个 int32 字段做符号转换，其余（含 `player_id` 和全部坐标）不动。
- 已验证：
  - 826 个 `.bin` 解析→回写，**字节级完全一致**（826/826）；
  - 对样本做功率 ×1.25，用官方 `udp_node_msgs_pb2` 逐字段比对：`player_id`、
    `states` 数量、非 power 字段差异 = 0；
  - 保存后生成同名 `.bak`，可随时回滚。
- 首次扫描 826 个文件约 11.7 s（8 进程并行），之后走 `%LOCALAPPDATA%\BotStudio\stats_cache.json`，
  热启动 < 0.1 s。

---

## 12. 快捷键

| 键 | 作用 |
| --- | --- |
| F5 | 重新扫描 storage |
| Ctrl+S | 保存当前选中的机器人 |

---

## 13. 排错

| 现象 | 处理 |
| --- | --- |
| 双击 bat 一闪而过 | 看同目录 `_bot_studio_error.log`；或命令行 `python bot_studio.py` 看报错 |
| 车库弹「缺少 Pillow」 | 按提示 `python -m pip install pillow`，或改用 bat 启动（自动选对解释器） |
| 车库内容一片黑 / 卡片空白 | 已修：贴图后延迟重绘 + 整页重绘兜底；仍黑请发截图 |
| 装备图是彩色噪声 | 已修：tgax 头前置字节跳过，见第 8 节；清 `gear_cache\*.png` 后重开 |
| 换主题后车库还是旧色 | 车库窗口重开一次（主题对新建窗口生效） |
| 列表为空 | 检查 `storage\bots\ghosts` 下的 `.bin`，或点「选择目录」重指 |
| 改完进游戏没变化 | 确认已「保存当前」，`enable_bots.txt` 不为 0，并重启 `standalone.py`（它只在启动时 `load_bots()`） |
| 车手名单没生效 | 游戏读 `storage\bot.txt` 或 `bot_teams.txt`，「保存名单」后重启服务端 |

---

## 14. 目录结构

```
bot_studio.py      主程序：扫描 / 曲线 / 批量 / 名单 / 工具 / 主题切换
studio_theme.py    主题调色板：DARK / LIGHT、系统深浅色检测、apply_palette
gear_db.py         装备库：ID ↔ 名称、图标匹配、索引缓存
gear_ui.py         车库窗口：分类瓷砖 / 卡片网格 / 装配预览 / profile 读写入口
zwift_assets.py    wad 解析、ztx→tgax→图片解码、客户端自动探测、国旗导出
profile_io.py      profile.bin 读写（保护非装备字段）
_launch.py         启动壳：依赖预检 + 崩溃日志与弹框
启动机器人编辑器.bat
docs/screenshots/  README 用截图
```

## 15. 署名

界面标题 `BOT STUDIO` +「浅墨殇影」徽章（浅桃底 + 橙色粗字圆角牌）；
窗口标题 `BOT STUDIO · 浅墨殇影 · Zoffline 机器人编辑器`。
