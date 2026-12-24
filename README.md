<p align="center">
  <img src="public/yyc3-family.png" alt="YYC³ Family" width="100%" />
</p>

<h1 align="center">YYC³ Comic AI Agent Archive · 编排层多智能体归档</h1>

<p align="center"><strong>漫画智能体编排与历史工程归档</strong></p>

<!-- yyc3:standard-badges -->
<p align="center">
  <a href="https://github.com/YYC-Cube/YYC3-Comic-ai-agent-archive/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/YYC-Cube/YYC3-Comic-ai-agent-archive/ci.yml?branch=main&style=flat-square&label=CI" alt="CI"></a>
  <a href="https://github.com/YYC-Cube/YYC3-Comic-ai-agent-archive/actions/workflows/deploy-pages.yml"><img src="https://img.shields.io/github/actions/workflow/status/YYC-Cube/YYC3-Comic-ai-agent-archive/deploy-pages.yml?branch=main&style=flat-square&label=Pages" alt="Pages"></a>
  <a href="https://agent-archive.yyc3.top"><img src="https://img.shields.io/badge/site-agent-archive.yyc3.top-00d4ff?style=flat-square&logo=githubpages&logoColor=white" alt="Live Site"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/YYC-Cube/YYC3-Comic-ai-agent-archive?style=flat-square" alt="License"></a>
  <a href="https://github.com/YYC-Cube/YYC3-Comic-ai-agent-archive"><img src="https://img.shields.io/github/last-commit/YYC-Cube/YYC3-Comic-ai-agent-archive?style=flat-square" alt="Last Commit"></a>
  <a href="https://github.com/YYC-Cube/YYC3-Comic-ai-agent-archive"><img src="https://img.shields.io/github/languages/top/YYC-Cube/YYC3-Comic-ai-agent-archive?style=flat-square" alt="Top Language"></a>
  <a href="https://github.com/YYC-Cube/YYC3-Comic-ai-agent-archive"><img src="https://img.shields.io/github/repo-size/YYC-Cube/YYC3-Comic-ai-agent-archive?style=flat-square" alt="Repo Size"></a>
  <a href="package.json"><img src="https://img.shields.io/badge/version-v0.1.0-blue?style=flat-square" alt="Version"></a>
  <img src="https://img.shields.io/badge/TypeScript-3178C6?style=flat-square&logo=typescript&logoColor=white" alt="TypeScript">
  <img src="https://img.shields.io/badge/Node.js-339933?style=flat-square&logo=nodedotjs&logoColor=white" alt="Node.js">
  <img src="https://img.shields.io/badge/MCP-8B5CF6?style=flat-square&logo=modelcontextprotocol&logoColor=white" alt="MCP">
  <a href="CONTRIBUTING.md"><img src="https://img.shields.io/badge/contributions-welcome-orange?style=flat-square" alt="Contributing"></a>
  <a href="CODE_OF_CONDUCT.md"><img src="https://img.shields.io/badge/code_of_conduct-v2.1-red?style=flat-square" alt="Code of Conduct"></a>
  <a href="SECURITY.md"><img src="https://img.shields.io/badge/security-policy-blueviolet?style=flat-square" alt="Security"></a>
</p>

> **_YYC³_**（YanYuCloudCube™ · 注册商标）
> _言启象限 | 语枢未来_
> **_Words Initiate Quadrants, Language Serves as Core for Future_**
> _万象归元于云枢 | 深栈智启新纪元_
> **_All things converge in cloud pivot; Deep stacks ignite a new era of intelligence_**

多智能体编排层脚手架与归档仓：预留 `orchestrator/`、`agent-runtime/`、`skills/`、`mcp-runtime/`、`skill-gateway/` 等目录，记录内容智能体编排的工程结构。

## ✨ 特性

- 编排与运行时目录（`orchestrator/`、`agent-runtime/`、`conductor/`）
- 技能与 MCP 能力（`skills/`、`skill-registry/`、`skill-gateway/`、`mcp-runtime/`）
- 组件与市场（`components/`、`plugin-marketplace/`、`store/`）
- 可观测性与工作流构建器（`observability/`、`workflow-builder/`）
- GitHub Pages 静态门户（agent-archive.yyc3.top）

## 🚀 快速开始

```bash
node --experimental-strip-types --check orchestrator/scheduler.ts
node --experimental-strip-types --check orchestrator/dgx_balancer.ts
```

<!-- yyc3:architecture -->
## 🧭 图标可视化架构

```text
┌──────────────────────────────────────────────────────────────┐
│  🧭 编排入口        orchestrator/ · conductor/ · workflow-builder│
├──────────────────────────────────────────────────────────────┤
│  🤖 智能体运行时    agent-runtime/ · agents/ · mcp-runtime/     │
├──────────────────────────────────────────────────────────────┤
│  🧩 技能与插件      skills/ · skill-registry/gateway/sandbox    │
│                    plugin-marketplace/ · components/ · store/  │
├──────────────────────────────────────────────────────────────┤
│  📈 观测与交付      observability/ · CI · GitHub Pages 门户      │
└──────────────────────────────────────────────────────────────┘
```

- **编排层**：`orchestrator/`、`conductor/`、`workflow-builder/`。
- **运行时**：`agent-runtime/`、`mcp-runtime/`，以及技能注册/网关/沙箱。
- **说明**：当前为脚手架占位仓，结构规范见团队文档；门户与 CNAME 已标准化。

<!-- yyc3:dev-docs -->
## 📚 开发文档

| 文档 | 说明 |
| --- | --- |
| [00-项目现状审核报告](docs/yyc3-top-20261224/00-项目现状审核报告.md) | 基线、文档/CI/安全现状审核 |
| [01-任务规划与节点目标](docs/yyc3-top-20261224/01-任务规划与节点目标.md) | 目标、节点与验收标准 |
| [02-执行日志与进度跟踪](docs/yyc3-top-20261224/02-执行日志与进度跟踪.md) | 实施记录与验证证据 |
| [03-总结文档与状态同步](docs/yyc3-top-20261224/03-总结文档与状态同步.md) | 交付总结、残留与交接 |

社区规范：[贡献指南](CONTRIBUTING.md) · [行为准则](CODE_OF_CONDUCT.md) · [安全政策](SECURITY.md) · [许可证](LICENSE)

## 📄 许可证

[MIT](LICENSE) © 2026 YanYuCloudCube™（YYC³）

---

> ***YanYuCloudCube***
> *言启象限 | 语枢未来*
> *Words Initiate Quadrants, Language Serves as Core for Future*
> *万象归元于云枢 | 深栈智启新纪元*
