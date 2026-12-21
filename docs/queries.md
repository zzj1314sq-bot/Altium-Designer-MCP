[返回首页](../README.md)　/　[安装与配置](../ad26-community/README.md)　/　[机器可读目录](../ad26-community/catalog.json)

# Altium Designer MCP 查询手册 · Community 1.4.0

[会话与文档](#session)　·　[工程与网络](#project)　·　[原理图](#schematic)　·　[PCB](#pcb)　·　[器件库](#library)

以下 24 条命令都通过 `ad26_query` 调用。每个 JSON 代码块对应一次工具调用的参数。可以用中文向 AI 提问，发给原生桥的参数仅支持 ASCII。路径和位号均为示例。

<a id="session"></a>
## 会话与文档

先调用 `ad26_runtime_status` 确认只有一个目标实例，再用 `ad26_health` 连接。查板、查库前，先核实活动文档的完整路径。若返回空对象，先在 AD 里激活目标文件。

```json
{"command":"application.get_active_document"}
```

| 命令 | 返回内容 |
| --- | --- |
| `application.get_active_document` | 当前视图对应的文档路径与类型 |
| `application.get_open_documents` | 工程文档及其加载、修改标记 |
| `application.get_version` | 宿主产品名与版本 |
| `application.ping` | 脚本版本、协议版本和接口转换错误计数 |

会话结束时单独调用 `ad26_stop`。它使用第 25 条原生命令 `application.stop_server`，不经过查询入口。

<a id="project"></a>
## 工程与网络

**U3 的每个引脚接到哪个网络？** 先确认目标工程，再用物理位号过滤。按 `pin` 排序，保留 `pin_name` 和 `net`，单列网络名为空的行。

```json
{"command":"project.get_nets","params":{"project_path":"C:\\Demo\\Radio.PrjPcb","component":"U3","limit":100}}
```

网络和 BOM 查询可能触发编译。先查看消息并确认源文件状态。网络名能说明逻辑连接关系，判断 PCB 是否已经布通还需检查铜连接和未布线项。

| 命令 | 适用场景 |
| --- | --- |
| `project.get_open_projects` | 区分实际设计工程、脚本工程和自由文档 |
| `project.get_focused` | 确认当前焦点对应的工程 |
| `project.get_project_path` | 核对工程目录和完整路径 |
| `project.get_documents` | 列出指定工程的逻辑文档 |
| `project.get_messages` | 提取违规描述和来源文档 |
| `project.get_compile_freshness` | 查看未保存文档等状态，编译时间可能未知 |
| `project.get_design_stats` | 统计原理图页、文档、器件和引脚 |
| `project.get_nets` | 用 `component` 或 `net_name` 筛选引脚 |
| `project.find_component` | 用 `search_text` 搜索位号或备注，注意子串匹配 |
| `project.get_bom` | 读取器件、封装和引脚列表 |

<a id="schematic"></a>
## 原理图

**这张图上有哪些端口和网络标签？** 激活目标 SchDoc，读取几何对象。坐标单位为 mil。若 `truncated` 为 true，先提高上限再统计。

```json
{"command":"generic.get_sch_geometry","params":{"scope":"active","limit":300}}
```

| 命令 | 适用场景 |
| --- | --- |
| `generic.get_sch_geometry` | 读取器件、引脚、导线、端口、网络标签、连接点和层次图纸对象 |
| `generic.query_objects` | 按位号子串查原理图器件，跨页查询时检查 `skipped_docs` |

<a id="pcb"></a>
## PCB

**逐层列出铜厚与介质参数。** 激活目标 PcbDoc 后执行以下查询。核对 `board_name` 和 `layers` 的顺序，厚度字段以 mil 表示。缺值或零值需回到叠层管理器确认。

```json
{"command":"pcb.get_layer_stackup"}
```

| 命令 | 适用场景 |
| --- | --- |
| `pcb.get_layer_stackup` | 查看层序、铜厚、介质类型、厚度与介电常数 |
| `pcb.get_components` | 按返回的位号查位置、旋转、层和封装，参见[首页示例](../README.md) |
| `pcb.get_board_statistics` | 查看器件、焊盘、过孔和未布线连接计数 |
| `pcb.get_mech_layer_names` | 列出机械层名称，用 `include_hidden` 包含隐藏层 |

<a id="library"></a>
## 器件库

**QFN-28 有哪些焊盘？** 在 AD 中打开并激活目标 PcbLib，替换下方的路径和封装名称。核对 `returned` 与 `pad_count`，再按编号整理焊盘形状、相对坐标、顶层尺寸和孔径。尺寸字段以 mil 表示。

```json
{"command":"library.get_footprint_pads","params":{"library_path":"C:\\Demo\\Radio.PcbLib","footprint_name":"QFN-28"}}
```

| 命令 | 适用场景 |
| --- | --- |
| `library.get_components` | 枚举 SchLib 中的符号 |
| `library.get_component_details` | 用 `component_name` 查看单个符号的参数与模型 |
| `library.get_footprints` | 列出 PcbLib 中的封装 |
| `library.get_footprint_pads` | 用 `footprint_name` 查看封装内的焊盘 |

发现问题时请附上版本、命令名、脱敏后的参数和错误信息。请勿在公开 Issue 中上传真实设计文件、客户路径或原始日志。
