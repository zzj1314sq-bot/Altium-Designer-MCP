# AD26 MCP · Community 1.4.0

把 Altium Designer 26 连接到支持 stdio 的 MCP 客户端。可查询当前工程、原理图器件和几何信息、PCB 叠层、符号及封装焊盘。

[安装与排障](ad26-community/README.md) · [命令清单](ad26-community/catalog.json) · [协议档案](ad26-mcp/README.md) · [硬件设计流程](hardware-design/README.md)

## 选择版本

| 版本 | 包含内容 | 获取方式 |
| --- | --- | --- |
| Community | 4 个 MCP 工具，24 条查询和 1 条停止命令，Python 客户端、原生脚本模板、离线测试 | [本仓库源码](ad26-community/README.md) |
| 付费配套 Skill | 原理图到 PCB 的差异预检、受控变更与保存重开核验，需配套完整版运行时 | 独立交付，暂未开放购买 |

## 快速开始

Windows x64，Python 3.12 或 3.13，适配 AD 26.7.1.25。下载后在仓库根目录运行，按本机实际安装位置指定 X2.EXE。

~~~powershell
python ad26-community/install.py --dest C:\Tools\AD26Read --exe "C:\Program Files\Altium\AD26\X2.EXE"
python ad26-community/smoke.py C:\Tools\AD26Read
~~~

按[接入说明](ad26-community/README.md)加载生成的配置。先在测试工程上依次调用 ad26_runtime_status、ad26_health、ad26_query。查询可触发编译，结果可能含工程数据。使用前确认客户端有权读取这些资料。

## 验证范围

公开版已通过本地独立安装、8 项单元测试、stdio 工具枚举和越界请求拒绝测试。分发版尚未在 AD 内重新编译及逐条验收。原生桥改编自 [eda-agent](https://github.com/salitronic/eda-agent)，保留[上游声明](ad26-community/NOTICE)和[许可](ad26-community/LICENSE)。

## 历史资料

[2026 年 11 月协议档案](ad26-mcp/README.md)中的 47 条命令和 5 个工具描述当时的开发环境。使用 Community 时以[实际命令清单](ad26-community/catalog.json)为准。仓库原有的 GitHub Actions 检查文档、示例和哈希，运行时的 Windows 检查见[安装说明](ad26-community/README.md)。
