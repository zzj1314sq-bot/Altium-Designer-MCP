# Altium Designer MCP · AD26 Community

<p align="center">
  <img src="docs/images/ad26-mcp.png" width="100%" alt="AD26 MCP · Community 1.4.0 · Altium Designer × Model Context Protocol">
</p>

<h3 align="center">用 AI 查询 Altium Designer 26 的原理图、PCB 和器件库</h3>

<p align="center">An independent Model Context Protocol server for Altium Designer 26 on Windows.<br>Inspect schematics, PCB layouts, nets, BOMs and footprint pads from Codex or another MCP client.</p>

<p align="center">
  <a href="https://github.com/zzj1314sq-bot/Altium-Designer-MCP/archive/refs/heads/main.zip"><b>下载源码 ZIP</b></a>　 ·　
  <a href="ad26-community/README.md">安装与配置</a>　 ·　
  <a href="docs/queries.md">查询手册</a>　 ·　
  <a href="https://github.com/zzj1314sq-bot/Altium-Designer-MCP/issues">反馈问题</a>
</p>

<p align="center">
  <img alt="Windows x64" src="https://img.shields.io/badge/Windows-x64-2563a7?style=flat-square">
  <img alt="Python 3.12 和 3.13" src="https://img.shields.io/badge/Python-3.12%20%7C%203.13-236c7c?style=flat-square">
  <img alt="MCP stdio" src="https://img.shields.io/badge/MCP-stdio-087968?style=flat-square">
  <a href="https://github.com/zzj1314sq-bot/Altium-Designer-MCP/actions/workflows/ad26-docs.yml"><img alt="文档校验" src="https://github.com/zzj1314sq-bot/Altium-Designer-MCP/actions/workflows/ad26-docs.yml/badge.svg"></a>
</p>

**Altium Designer MCP** 是面向电子设计自动化（EDA）的独立项目。打开本机工程，在 Codex 等支持 stdio 的客户端中用中文提问，就可以核对器件位置、引脚网络、板层和焊盘尺寸。社区版提供 **4 个 MCP 工具、24 条设计查询** 和停止桥接服务的命令，不提供设计写入或保存入口。

## 从对话到设计数据

1. **确认查询对象。** [Python 客户端](ad26-community/python/lifecycle.py) 核对 AD26 进程、可见窗口和会话身份。如果有多个候选实例，自动连接会停止。
2. **读出工程数据。** [原生桥](ad26-community/native/Dispatcher.pas.in) 通过 DelphiScript 把查询分发到工程、原理图、PCB 或器件库。下方 U3 示例使用 [PCB 器件枚举](ad26-community/native/PCB.pas.in)。
3. **检查结果是否完整。** [查询手册](docs/queries.md) 列出每条命令的用途和常见限制。查询器件时要核对总数与返回数，跨页查询还要查看被跳过的文档。

## 从一个位号开始

> 当前这块板上的 **U3** 在哪一层？用的什么封装，旋转了多少度？

![模拟查询结果。U3 位于顶层，封装为 QFN-28，旋转角为 90 度。](docs/images/find-u3.png)

*示例数据，按公开版返回字段绘制。* 在这个例子里，U3 位于顶层，使用 QFN-28 封装，旋转角为 90°。

<details>
<summary><b>展开查看 AI 怎样查到 U3</b></summary>

先用 `ad26_query` 核对活动文档的完整路径，确认它是目标 PCB。

```json
{"command":"application.get_active_document"}
```

再读取器件列表。下面的 JSON 是第二次调用 `ad26_query` 的参数。

```json
{"command":"pcb.get_components","params":{"limit":2000}}
```

在 `data.components` 中精确匹配 `designator == "U3"`，读取 `footprint`、`layer` 和 `rotation`。如果 `returned < count`，说明还有器件未返回。此时找不到 U3，应先提高上限再查。

</details>

## 还有哪些问题可以问？

| 场景 | 可以直接发给 AI 的问题 | 查询入口 |
| :--- | :--- | :--- |
| 原理图 | 列出这张图上的端口、网络标签和连接点，保留坐标。 | [图纸几何](docs/queries.md#schematic) |
| 网络 | 把 U3 的引脚号、引脚名和网络名整理成表。 | [引脚与网络](docs/queries.md#project) |
| PCB | 按叠层顺序列出铜厚、介质厚度和介电常数。 | [叠层与板级统计](docs/queries.md#pcb) |
| 封装库 | 找到 QFN-28，核对焊盘编号和尺寸。 | [符号与封装](docs/queries.md#library) |

[查看 24 条查询和参数示例 →](docs/queries.md)

## 快速接入

**1 · 安装到新目录**　下载并解压源码，在仓库根目录打开 PowerShell。将 `--exe` 换成你的 AD26 路径，`--dest` 使用尚未创建的短英文路径。

```powershell
python ad26-community/install.py --dest C:\Tools\AD26Read --exe "C:\Program Files\Altium\AD26\X2.EXE"
python ad26-community/smoke.py C:\Tools\AD26Read
```

**2 · 加载 MCP**　将安装目录里的 `codex.fragment.toml` 或 `mcp-ad26.fragment.json` 合入相应客户端配置，重新载入客户端。详见[安装与排障](ad26-community/README.md)。

**3 · 发起首次查询**　只打开一个 AD26 实例，加载已保存的测试工程，把下面这句话发给 AI。

> 先用 ad26_runtime_status 检查实例，再用 ad26_health 核对连接。如果通过，请用 ad26_query 列出打开的工程和当前活动文档的完整路径。

结束时用 `ad26_stop` 停止桥接服务，AD 保持打开。

> [!IMPORTANT]
> 目标版本为 **AD 26.7.1.25**。社区版已通过离线安装、8 项单元测试和 stdio 工具检查，尚未在 AD 内重新编译并逐条验收。网络和 BOM 查询可能触发编译。查询结果可能包含工程路径和设计数据，请确认客户端有权处理这些资料。

## 版本与工程资料

- **[社区版源码](ad26-community/README.md)** · [命令清单](ad26-community/catalog.json) · [硬件设计流程](hardware-design/README.md)
- **独立配套 Skill** · 增量同步预检、受控变更和保存重开核验需要另行交付的完整版运行时。两套付费 Skill 均未包含在社区版中，暂未开放购买。
- **[历史协议档案](ad26-mcp/README.md)** · 记录早期开发环境。社区版支持范围以本页查询手册为准。

本项目由 [zzj1314sq-bot](https://github.com/zzj1314sq-bot) 维护。AD26 适配工作涵盖会话识别、查询接口、独立安装和离线验证。原生桥改编自 [eda-agent](https://github.com/salitronic/eda-agent)。感谢 George Saliba 的工作。详见 [NOTICE](ad26-community/NOTICE) 和 [LICENSE](ad26-community/LICENSE)。
