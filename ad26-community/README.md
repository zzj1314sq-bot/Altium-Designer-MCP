# AD26 MCP Community 1.4.0

在 MCP 客户端中查看 Altium Designer 26 的工程、原理图、PCB 和库。适合回答“当前工程有哪些器件”“这个封装有哪些焊盘”“哪些原理图没有加载”等问题。原生桥和 Python 客户端都移除了设计写入、工程开关、通用进程派发和增量同步入口。

**Windows x64 · Python 3.12 或 3.13 · AD 26.7.1.25 · stdio**。运行时只用 Python 标准库。安装器不会下载 Altium、启动程序或修改已有 MCP 配置。移植后的版本已做离线验证，尚未在 AD 中重新编译验收。请先使用独立的测试工程。

## 安装到新目录

在当前目录打开 PowerShell。把示例中的 X2.EXE 路径换成本机实际路径。目标目录须位于当前用户可写的本地磁盘，使用简短英文路径，不能已存在。

```powershell
python install.py --dest C:\Tools\AD26Read --exe "C:\Program Files\Altium\AD26\X2.EXE"
python smoke.py C:\Tools\AD26Read
python -m unittest discover -s C:\Tools\AD26Read
```

1. 从安装目录复制 `codex.fragment.toml` 中的一节到 Codex 配置，或把 `mcp-ad26.fragment.json` 中的服务器条目合入支持 stdio 的客户端。已有同名服务时请先备份配置并另取客户端名称。不要同时连接同一 AD 实例。
2. 重新载入客户端，确认发现下表四个工具。先调用 `ad26_runtime_status`。只打开一份目标版本的 AD26，并加载一个已保存的测试工程。关闭模态对话框。
3. 调用 `ad26_health`。它会向已运行的 AD 转发脚本启动请求。确认本次 activity.log 新增 `_session_start`、首个计时器回调和匹配的 epoch，ping 版本与 [catalog.json](catalog.json) 一致，接口转换错误计数为零。
4. 用 `ad26_query` 查当前工程，再与 AD 窗口里的工程逐项对照。停止时调用 `ad26_stop`。空闲 30 秒桥会自动停止。

| 工具 | 功能 |
| --- | --- |
| `ad26_runtime_status` | 查看进程、可见窗口和会话标记，不启动服务 |
| `ad26_health` | 连接单一宿主并验证版本和会话身份 |
| `ad26_query` | 调用 24 条查询命令，完整枚举见 [目录](catalog.json) |
| `ad26_stop` | 停止绑定的原生桥，保留 AD |

## 查询示例

下面每行是一次 `ad26_query` 的参数。

```json
{"command":"project.get_open_projects"}
{"command":"application.get_active_document"}
{"command":"generic.query_objects","params":{"scope":"active","object_type":"component","limit":25}}
{"command":"pcb.get_layer_stackup"}
```

先核实活动文档和完整路径。PCB 和库查询可能依赖焦点，同名库建议分开加载。网络与 BOM 查询可能触发编译，检查消息、跳过的文档、返回上限和截断字段。入站参数仅接受 ASCII。查询会写本地 IPC 日志，结果可能含工程路径、网络与 BOM，请仅连接获准处理这些资料的客户端。

## 故障处理和卸载

- 无宿主、多个候选、版本不符或弹窗阻塞时先处理实际环境。遇到 `START_OUTCOME_UNKNOWN` 请保留安装目录下的 ipc 记录，核对本次启动结果，避免重复派发。
- `Source integrity mismatch` 表示分发文件内容有变化。用保留 LF 换行的干净源码重新安装。每次安装生成单独的会话 ID、脚本路径与文件校验值，安装后请勿移动目录。
- 停止桥，移除对应客户端配置，确认 AD 已卸载该脚本并备份所需日志后，方可移除独立安装目录。

原生桥包含 [eda-agent](https://github.com/salitronic/eda-agent) 衍生代码。上游署名及许可见 [NOTICE](NOTICE) 和 [LICENSE](LICENSE)。不包含 Altium 软件、许可证、真实工程或器件库。
