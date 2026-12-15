<p align="center">
  <img src="web/assets/logo.svg" width="64" height="64" alt="Silicon Canvas Logo">
</p>

<h1 align="center">Silicon Canvas</h1>

<p align="center"><strong>看见架构，清晰呈现</strong></p>

<p align="center">
  <a href="https://du-du-wang.github.io/silicon-canvas/">网页演示</a>
</p>

**让 AI 画出好看的架构图，更画出清楚的设计。**

画芯片架构图时，模块放错一层、数据线接错一个端口，读者理解的就可能是另一套设计。Silicon Canvas 帮你把系统组成、数据路径和关键机制讲清楚，减少反复试提示词的时间。

把需求告诉 AI 助手，它会安排布局和视觉层次，调用图片工具生成图像，再对照你的描述检查结果。你可以继续说“让四个计算簇共用一条互联”或“只突出越界补零的部分”，逐步改到适合文档、评审或演示的程度。

## 实际作品

| SoC 架构概览 | 算法数据流 | 产品渲染 |
| --- | --- | --- |
| [![SoC 平面架构图，展示计算簇、共享资源、存储接口与主机 I/O](docs/assets/soc-architecture.png)](docs/assets/soc-architecture.png) | [![Attention 数据流，展示 Q、K 转置、分数矩阵、Softmax 与 V 汇合后的输出](docs/assets/attention-dataflow.png)](docs/assets/attention-dataflow.png) | [![SoC 产品概念渲染，展示计算、存储、管理与 I/O 功能分区及外部设备](web/assets/render-examples/functional-soc.png)](web/assets/render-examples/functional-soc.png) |

更多作品见 [网页演示](https://du-du-wang.github.io/silicon-canvas/#showcaseTitle)。

## 让 AI 助手帮你安装

把这段话发给你的 AI 助手即可。

```text
请帮我安装 https://github.com/du-du-wang/silicon-canvas
在 Codex 里优先安装插件，其他客户端配置 MCP。
安装后请确认工具能启动，并给我一个可以直接试画的例子。
```

完整绘图流程需要助手具备图片生成能力。默认使用助手自身的模型理解需求，无需另配 DeepSeek API Key。

### 安装 Codex 插件

需要支持插件的 Codex 和 Python 3.11 或以上版本。请确认终端能运行 `python`。

```sh
codex plugin marketplace add du-du-wang/silicon-canvas
codex plugin add silicon-canvas@silicon-canvas
```

新建会话后即可使用。首次启动需要联网准备本机环境，之后会复用缓存。插件已包含 MCP 服务。已有用户请看[插件升级说明](docs/mcp.md#升级插件)。

### 其他 Agent

从 [GitHub Releases](https://github.com/du-du-wang/silicon-canvas/releases/latest) 选择适合自己的包。

| 使用场景 | 下载文件 | 使用方法 |
| --- | --- | --- |
| Windows x64 | `silicon-canvas-mcp-windows-x64.zip` | 解压完整目录，按包内 `MCP-CONFIG.json` 配置即可，无需 Python |
| Python 3.11+ | `.whl` | 用 pip 安装，将 `silicon-canvas-mcp` 的绝对路径配置为 MCP 启动命令 |
| 从源码构建 | `.tar.gz` | 解压后按 [MCP 指南](docs/mcp.md) 运行安装脚本 |
| 自行托管网页 | `silicon-canvas-web.zip` | 解压到静态站点目录，详见 [Web 指南](docs/web.md) |

## 开始画图

| 想讲清什么 | 试着这样描述 |
| --- | --- |
| 系统架构 | 四个计算簇各有独立 L1，共享一套互联。画清读请求如何分到两路 HBM。 |
| 微架构 | 画两条向量执行通路，突出它们如何共享寄存器文件。 |
| 算法数据流 | 画出 Q 乘 K 转置的过程，用格子表示矩阵形状，标出相乘时要对齐的维度。 |
| 访存行为 | 一次 TMA 加载覆盖六格，最后两格越界。画清楚从 HBM 搬到 SMEM 后哪里补零。 |
| 产品渲染 | 做一张图像传感器的分层爆炸图，标出盖板、感光芯片、逻辑芯片与基板。 |

不必预先选择图的类型和风格。拿到图片后，可以接着说“把两个内存控制器放在互联下方，把返回路径淡化”。助手会根据实际成图决定局部修改还是重新生成。

技术文档定稿前，请复核标签、连接方向、数值和矩阵维度。产品渲染仅表达设计概念。详见[适用范围](docs/scenes.md)和[验证说明](docs/validation.md)。

## 网页演示版

[网页演示](https://du-du-wang.github.io/silicon-canvas/) 用于生成提示词和下载绘图包。连接自己的 DeepSeek 或兼容服务，描述需求，再把提示词和必要的参考图交给图片生成工具。

![Silicon Canvas 网页工作台](docs/assets/workspace.png)

API Key 仅保存在当前页面内存，请求直接发往你选择的服务。使用与服务兼容性见 [Web 指南](docs/web.md)，数据处理见 [隐私说明](docs/privacy.md)。

## 参与贡献

欢迎贡献通用绘图策略、Agent/Web 体验、可复现的问题与可公开示例。提交问题时请附输入、实际结果和复现步骤；图形策略改动应兼顾不同主题与结构，避免只对单张展示图调优。开发、测试和分发物构建见 [贡献指南](CONTRIBUTING.md)。

## 许可证与安全

原创代码采用 [MIT](LICENSE) 许可。随包字体与其他资源遵循各自许可，见 [第三方资源](docs/third-party.md)。厂商和论文原图的版权不属于项目 MIT 许可，参考原图不随发行包分发。

请勿把 API Key 或未获授权的内部设计放入公共 Issue。漏洞报告方式见 [安全说明](SECURITY.md)。
