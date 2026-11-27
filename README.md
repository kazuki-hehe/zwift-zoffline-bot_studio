# BOT STUDIO · 浅墨殇影

Zoffline 机器人可视化编辑器：直接读写 `zwift-offline` 的 `storage` 目录，
把 826 个 Ghost `.bin` 的功率曲线、车手名单、装备外观全部搬到一个界面里改。

![主界面：曲线编辑](docs/screenshots/01-main.png)

## 功能一览

| 模块 | 能做什么 |
| --- | --- |
| 曲线编辑 | 框选区间后改功率 / 平滑 / 限幅 / 截取，重采样控制机器人在路上的真实速度 |
| 批量处理 | 按点数、时长、均功率、均速、爬升、断档筛选，成套套用同一套变换 |
| 车手名单 | 逐格编辑 `bot_teams.txt`，旗帜 + 国名列表选国家，可手动加载任意名单文件 |
| 车库 | 7 类装备可视化（车架 / 轮组 / 车衣 / 头盔 / 眼镜 / 鞋子 / 袜子），图形直接来自本地客户端 |
| 存档 | 读写 Zwift 客户端 / 服务端的 `profile.bin`，只改装备字段，其余原样保留 |
| 工具 | 机器人倍数、体检、备份、导出 CSV/JSON |

---

## 1. 启动

双击目录里的 **`启动机器人编辑器.bat`**。

bat 会按 `312 → 313 → 314 → 315 → 311 → 310` 顺序探测本机 Python，
**只挑同时能 `import tkinter` 和 `import PIL`（Pillow）的那个**；如果只有带 tk 没带 Pillow 的版本，
会自动 `pip install pillow`（清华源）后继续。找不到可用解释器才停下来报错。

随后通过 `_launch.py` 以 `pythonw` 启动（无控制台，界面干净）。若启动过程中崩溃：

- 详细 traceback 写入同目录 `_bot_studio_error.log`；
- 同时弹出错误框，不会再出现"双击了但什么都没有"的情况。

车库窗口构建失败会写 `_garage_error.log`；缺少 Pillow 时弹的是中文安装指引而不是裸 traceback。

---

## 2. 界面分区

- **顶部条**：Z 标 + `BOT STUDIO` + 橙色署名「浅墨殇影」；右侧：选择目录 / 重新扫描 F5 /
  保存当前 / 保存全部；最右橙色计数块是识别到的机器人数量（默认 826）。
- **左栏 · 机器人列表**：搜索 +「世界」「路线」筛选；表头点击排序（文件 / 点数 / 时长 /
  均功率 / 峰值 / 均速 / 爬升 / 断档）。黄色行 = 有未保存改动，红色行 = 点数 < 200。
- **右上 · 曲线区**：72% 高度画功率（橙色面积 + 描边）叠加速度（青色线），
  下 28% 是海拔（绿色）。鼠标悬停出十字线与数值浮窗，按住拖动即框选区间，
  所有编辑只作用于框选部分。
- **右下 · 四个标签页**：曲线编辑 / 批量处理 / 车手名单 / 设置·工具。
- **底部状态栏**：扫描进度、匹配数量、保存结果。

---

## 3. 曲线编辑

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

**为什么"实际移动速度"要重采样？** 服务端 `standalone.py` 里 `bot_update_freq = 3`，
`play_bots()` 每 3 秒把 `bot.position += 1` 取 `route.states[position]`，**不看时间字段**。
所以机器人快慢只取决于"记录点有多密"：抽稀一半跑快一倍，加密一倍跑慢一半。
`speed` 字段只是仪表上显示的数字。

---

## 4. 批量处理

1. 上半部设筛选：点数 <、时长 <、均功率 >、均速 >、爬升 >、断档 ≥（空着 = 不限）。
2. 点「预览匹配」，下方明细表列出命中的文件（最多 400 行，点一行跳到左侧并画曲线）。
3. 下半部选操作：功率缩放 / 目标功率 / 平滑 / 限幅 / 重采样，
   「不限于筛选结果」决定只处理匹配项还是全部。
4. 附加动作：「导出匹配汇总 CSV」「移到回收目录」。

⚠ 批量操作**直接写盘**（每文件首次改写自动生成 `.bak`），不逐条确认。先预览数量再动手。

---

## 5. 车手名单（bot_teams.txt）

![车手名单页](docs/screenshots/02-riders.png)

- 顶部：`文件名 · 人数`、**加载名单… / 默认名单 / 重新加载 / 保存名单 / 导出 JSON**。
- 表格列：国家（旗帜 + ISO）/ # / 性别 / 名 / 姓·队 / 骑行服 / 车架。
  **单击任意单元格原地编辑**，性别点一下在男/女之间切换。
- 右侧详情卡：国旗徽章 + 姓名 + 名 / 姓 / 国家 / 骑行服 / 车架 / 前轮 / 后轮 / 性别，
  底部橙色「车库 · 装备图形」直接跳去装装备。
- 批量条：+添加 / 复制 / 删除 / 队名后缀 / 国家 / 地区 ▾ / 统一 / 取选中行装备。

### 加载任意名单文件（可选）

- **加载名单…**：弹出文件对话框，默认定位到 `storage\bot_teams.txt`，可切到任意目录选
  `bot.txt` / `bot_teams.txt` / `.json`；载入后左上显示 `文件名 · 人数`。
- 选过的路径记在 `tools\.studio_prefs.json`，下次启动自动加载它。
- **默认名单**：一键切回 `storage` 下的默认名单。
- **保存名单**：写回**当前加载的那个文件**（首次覆盖自动生成 `.bak`）；
  想另存别处用「导出 JSON」。有未保存改动时切换文件会先确认。
- 名单 JSON 支持两种格式：`{"riders":[...]}` 与纯数组 `[...]`。

---

## 6. 国家 / 地区 · 旗帜列表选择

![国家选择面板](docs/screenshots/03-country.png)

工具栏 **国家 / 地区 ▾** → Zwift 同款面板：旗帜 + 英文国名 + ISO + 国家码，共 112 项，
可输入关键词过滤（国名、ISO、代码都能搜），点一行即写入。

- 选中若干行 → 只改这些；不选行 → 改全部。
- 右侧详情卡的国家也是可点按钮（显示 `SI / 705 ▾`），点它只改当前这位。
- 国旗直接读客户端 `assets\UI\flags\flags.wad` 导出（107 面，42×21），离线可用。

---

## 7. 车库 · 装备图形化

「车手名单」页 → **车库 · 装备图形**。

![车库 · 车架](docs/screenshots/04-garage-frame.png)

![车库 · 车衣](docs/screenshots/05-garage-jersey.png)

![车库 · 轮组](docs/screenshots/06-garage-wheel.png)

- 左侧 7 分类：车架 / 轮组 / 车衣 / 头盔 / 眼镜 / 鞋子 / 袜子。
- 中间卡片网格（浅灰卡 + 名称条 + 橙色选中框 + 绿勾，与 Zwift 车库一致），
  每页 120 件，顶部 `‹ 1/2 ›` 翻页，可搜索品牌或型号，可勾「只看有图」。
- 右侧 **装配预览**：选中装备大图（640×512 解码）+ 该车手 7 个槽位的装配清单，
  点卡片或点清单行都能切分类。
- 底部橙色 **应用到车手** → 写入当前车手对应字段（`bike_frame` / `bike_wheel_front` +
  `bike_wheel_rear` / `ride_jersey` / `ride_helmet_type` / `glasses_type` /
  `ride_shoes_type` / `ride_socks_type`），回名单页点「保存名单」落盘。

### 图形从哪来（全离线）

1. `assets\...\*.wad` 里的 `UI/WhiteOrangeTheme/JerseyIcons`、`Customization` 缩略图；
2. `data\UI\WhiteOrangeTheme\Customization\{Frames,Wheels,Hats,Helmets,Glasses,Shoes,Gloves,BodyTypes}`
   下已解包的 `.ztx`（`ZHR` 头 + zlib → tgax → DXT1/DXT5 解码）；
3. 装备 ID ↔ 名称来自离线 `GameDictionary.xml`。

tgax 头第 1 个 u16 是「DXT 数据前还有多少字节要跳过」：大多数贴图为 0，少数（如
`Wheel_BlackIncThreeZero2026`、`Wheel_Cadex4SpokeDisc65`、`Frame_CannondaleSuperSixEvo2026`）
是 14，不跳过就会解成彩色噪声——已按该字段跳过，这几件现在正常出图。
改了 `zwift_assets.py` 的解码逻辑后，清掉 `tools\gear_cache\*.png` 才会重新解码。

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
客户端没存整件位图；"人物骑整车"的成品图同理不存在。

---

## 8. 读写客户端存档 profile.bin

车库右上角两个按钮对接 protobuf 档 `PlayerProfile`（每个车手一个 `profile.bin`）：

- **读取客户端档**：默认打开 `storage\robopacers\`，解出车架 / 前后轮 / 车衣 / 头盔 /
  眼镜 / 鞋子 / 袜子 / 手套灌进装配清单，卡片选中框跟着跳，标题变「某某 · 客户端档」。
- **写入客户端档**：解析原档 → **只改装备字段** → 序列化回去；姓名 / ID / 体重 / FTP /
  成就原样保留，首次写生成 `.bak`。

字段对照（`protobuf/profile.proto`）：`bike_frame=24`、`bike_wheel_front=22`、
`bike_wheel_rear=23`、`bike_frame_colour=27`、`ride_jersey=20`、`ride_helmet_type=15`、
`glasses_type=16`、`ride_shoes_type=17`、`ride_socks_type=18`、`ride_gloves=19`。

---

## 9. 自动扫描客户端

打开车库时后台自动定位 Zwift 根目录：`ZWIFT_ROOT` 环境变量 → `C/D/E/F…:\Zwift`、
`\Games\Zwift`、`\Program Files\Zwift`，要求同时存在 `assets` 与 `data`。

扫描完记录资源指纹（assets/data 路径 + wad 数量 + ztx 数量）。
指纹一致直接用缓存（秒开）；客户端升级或换盘后自动重建索引（约 30 秒，带进度小窗，不卡界面）。
想强制重建：删 `tools\gear_cache\asset_index_v2.json` 与 `asset_index_v2_meta.json`。

---

## 10. 设置 · 工具

- **机器人倍数**：读写 `enable_bots.txt`（1~100），「关闭机器人」写 0。
- **体检**：扫过短（< 200 点）/ 断档（相邻点 worldTime 差 > 4.2 s），结果打在输出框；
  「清理过短」是移到回收目录而不是删。
- **备份 storage**：整目录打包。

---

## 11. 数据安全

- `.bin` 是 `udp_node_msgs.Ghost`：外层 `player_id` + `states`，每个 `PlayerState`
  40 来个字段（worldTime / roadTime / speed / power / roadPosition / cadence /
  heartrate / heading / lean / climbing / x,y,z / route …）。
- 程序按原顺序、原 wire 类型解析并原样写回，只对 `power`、`climbing`、`time` 做符号转换，
  `player_id` 与全部坐标不动。
- 已验证：826 个 `.bin` 解析→回写**字节级完全一致**；功率 ×1.25 后用官方 pb2 逐字段比对，
  非 power 字段差异 = 0；保存必生成 `.bak`。
- 首次扫描 826 个文件约 11.7 s（8 进程并行），之后走缓存，热启动 < 0.1 s。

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
| 双击 bat 一闪而过 | 看同目录 `_bot_studio_error.log`；或直接命令行跑 `python bot_studio.py` 看报错 |
| 车库弹「缺少 Pillow」 | 按提示执行 `python -m pip install pillow`，或改用 bat 启动（会自动选对解释器） |
| 车库内容一片黑 / 卡片空白 | 已修：贴图后延迟重绘 + 整页重绘兜底；仍黑就把截图发出来 |
| 个别装备图是彩色噪声 | 已修：tgax 头前置字节跳过问题，见第 7 节；清 `gear_cache\*.png` 后重开 |
| 列表为空 | 检查 `storage\bots\ghosts` 下的 `.bin`，或点「选择目录」重指 |
| 改完进游戏没变化 | 确认已「保存当前」，`enable_bots.txt` 不为 0，并重启 `standalone.py`（它只在启动时 `load_bots()`） |
| 车手名单没生效 | 游戏读 `storage\bot.txt` 或 `bot_teams.txt`，「保存名单」后重启服务端 |

---

## 14. 目录结构

```
bot_studio.py      主程序：扫描 / 曲线 / 批量 / 名单 / 工具
gear_db.py         装备库：ID ↔ 名称、图标匹配、索引缓存
gear_ui.py         车库窗口：分类瓷砖 / 卡片网格 / 装配预览 / profile 读写入口
zwift_assets.py    wad 解析、ztx→tgax→图片解码、客户端自动探测、国旗导出
profile_io.py      profile.bin 读写（保护非装备字段）
_launch.py         启动壳：依赖预检 + 崩溃日志与弹框
启动机器人编辑器.bat
docs/screenshots/  README 用截图
```

## 15. 署名

界面标题 `BOT STUDIO 浅墨殇影`，窗口标题 `BOT STUDIO · 浅墨殇影 · Zoffline 机器人编辑器`。
