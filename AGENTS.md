# AI Agent Entry Guide

本文件是仓库的**跨工具 AI 入口适配层**，不是规范正文。
统一规范源在 `docs/ai-standards/`，详细后端架构权威文档仍在 `docs/architecture/system-design.md`。

## Read Order

任何任务都先读：

1. `docs/ai-standards/index.md` — 规范地图与权威关系

然后根据任务类型按需补读下表对应的页面，**不要无差别地一次性读完所有标准页**。

## 公开仓库的隐私边界

本仓库是**公开仓库**，任何被 git 跟踪的文件都会对所有人可见。

- 真实 IP、域名、主机名、实例/资源 ID、内网网段、VPC/交换机/安全组 ID、账号与用户名、
  密钥路径、端口、服务器规格与内存容量，**不得出现在被跟踪的文件里**。
- 私有资料只放 `config/private/`（已在 `.gitignore`），引用入口是
  `docs/guides/private-inventory.md` 与 `docs/guides/private-secrets.md`。
- 任务、计划、复盘、PRD 与文档正文用占位符描述拓扑（如 `<ENTRY_NODE>`、`<APP_DOMAIN>`），
  需要真实值时写"见私有清单"，不要就地复制。
- 临时导出、截图转写、会话记录不要放进仓库目录；确需暂存时先加进 `.gitignore`。
- 提交前自查 `git diff --cached` 与 `git status`，确认没有真实标识和临时转储文件。

## When To Read Which Standard

| 标准页 | 何时必须读 | 何时可以跳过 |
|---|---|---|
| `docs/ai-standards/index.md` | 任何任务开始时 | 永远不跳过 |
| [共享 Checks](docs/ai-standards/checks/index.md)、[项目 Checks](docs/checks/index.md) | 实现或审查变更时按风险选条目，交付前核对证据。修复后按项目共享边界自动回传可复用检查 | 纯问答、无行为描述变化的排版 |
| `docs/ai-standards/architecture.md` | 新增/修改 `src/backend/` 下的模块、调整跨层依赖、新增 engine 或 infrastructure 实现、新增对外 HTTP/CLI 入口 | 只改 `frontend/`、文档、测试、构建脚本时 |
| `docs/architecture/system-design.md` | 开始**任何**新的后端功能、新增四层之间的契约、改动 composition root、新增独立服务边界 | 已经只是小范围 bugfix 或参数调整，不动层间契约时 |
| `docs/ai-standards/code-reuse.md` | **任何**新增或修改代码前；考虑提取 helper、判断是否复制粘贴、函数参数 ≥4 个、文件接近 500 行、运行 `just lint --reuse` 之前；交付前必须完成其中的 **AI 编码自检清单** | 纯文档排版或纯配置改动且无任何代码逻辑变更 |
| `docs/ai-standards/naming.md` | 新增 Python 变量、函数、类、模块；命名风格不确定时 | `tests/playwright-e2e/` 内的 TypeScript 改动 |
| `docs/ai-standards/comments-docstrings.md` | 新增/修改公共 Python API；写模块/类/函数 docstring；做文件 I/O 涉及编码问题 | 仅改私有实现细节且不涉及公共 docstring 时 |
| `docs/ai-standards/documentation.md` | 改动公共函数签名、配置项、业务流程；新增长期文档页；更新 `mkdocs.yml` 导航；依赖可能变化的上游知识或线上环境现状 | 纯内部重构且无对外行为或文档变化 |
| `docs/ai-standards/testing.md` | 准备验证策略；改动 API/CLI/前端流程/后台任务/持久化/启动或部署；写 PRD 的 Realistic Validation Plan | 仅改注释或纯文档排版 |
| `docs/ai-standards/issue-pr.md` | 创建、编辑或审查 Issue、PR 及其模板时 | 不涉及提交内容时 |
| `docs/ai-standards/tooling.md` | 选择运行命令；改 `justfile` / `pre-commit` / `mkdocs` / Docker 配置；处理 PRD 归档流程；处理 lint flag 或重复检测 hooks；清理本地 Git 分支 | 在已熟悉常用 `just` 命令、且本次不动工具链配置时 |

`tests/playwright-e2e/` 是独立 TypeScript/Node 包，遵循该目录自己的 `README.md`，不强制套用 Python 规范。

## 私有运维资料的查找入口

已迁移的本机目录通过 `vault`、`secret` 与现有查询入口操作，详见 [本机加密配置库](docs/guides/local-vault.md)。

用户询问项目已经登记的服务器、应用、开发服务 URL、账号或凭据时，先阅读 `docs/guides/private-inventory.md` 与 `docs/guides/private-secrets.md`，再按资料类型查找：

新服务器的操作授权边界也按该指南处理：只问 SSH 连通性时仅检查、不登记；明确要求登记/记录或重复完整流程时直接执行；请求含糊时先检查连通性，再询问是否登记并保存状态快照。

- 服务器、SSH 引用和应用部署信息：`config/private/servers.toml`。
- 数据库、缓存及其他开发服务的 URL、用户名和凭据关联：使用 `just service-list` / `just service-show <名称>`；底层元数据在 `config/private/services.toml`。
- OpenSandbox 等已部署服务的访问地址：运行 `just private-config-show`，在对应服务器的应用清单里找 `url` 字段；先完整看一遍该应用记录，不要只按关键词过滤输出。
- 密码与 Token 保存在 `config/private/secrets.env`。不要直接读取或打印该文件；按指南将凭据注入可信命令。列表与详情只显示凭据是否已配置，不显示密码。

涉及 Swarm 的入口/算力分离、隧道出口、换算力节点或入口节点时，先读
`docs/guides/swarm-production.md`。

数据库优先用 `zata-ops service list/show/alias/test/diagnose/update` 和 `zata-ops db tables/query`，完整连接串别名及 Excel 导出见 `docs/guides/database-query.md`。清单描述登记信息；用户询问服务此刻是否可用时，需要另做实时检查并说明核验时间。

## Critical Summary

- 发现故障时，说明已确认的原因、判断依据和可执行的解决步骤。无法确认根因时，明确说明尚未确认，列出有依据的可能原因，并按优先级给出验证或排除步骤。
- 本仓库是公开仓库：被跟踪文件不得包含真实 IP、域名、账号、凭据或云资源 ID，私有值只写进 `config/private/`
- 后端必须遵守四层依赖方向：
  `src/backend/api/ -> src/backend/core/ -> src/backend/engines/ -> src/backend/infrastructure/`
- Python 项目优先使用 `uv` 和 `just`
- 公共 Python API 使用 Google Style Docstrings
- Python 文本文件 I/O 必须显式写 `encoding="utf-8"`
- 变量命名必须具有来源、类型或状态语义，避免 `data`、`item`、`res`
- 新增或修改代码前先搜索现有实现；禁止复制粘贴后微调，参数超过 4 个时收敛到对象
- 除非用户明确要求，否则不要自动执行 `git add`、`git commit`、`git push` 等 Git 变更操作
- 收尾时及时删除已确认合并或过期且没有未合并工作的本地分支；squash/rebase merge 不能只靠提交祖先关系判断，细则见 `docs/ai-standards/tooling.md`。不要自动删除远端分支
- 单代码文件非空行不超过 1000 行；`just lint` 会对此发出警告
- PRD 对应任务全部完成后：将已完成项打勾，所有 Acceptance Checklist 条目达到完成态后，再将 PRD 从 `tasks/pending/` 归档到 `tasks/archive/`
- PRD 必须包含 Realistic Validation Plan，验收清单需覆盖最高可行保真度的真实入口验证，或说明无可执行行为变更
- 遇到易变的上游知识或线上环境信息时，先核验权威文档或实时状态，并记录核验时间与证据；规则见 `docs/ai-standards/documentation.md`
- 变更代码时同步更新 `docs/` 与 `mkdocs.yml`
- `tests/playwright-e2e/` 是独立 TypeScript/Node 包，使用 `npm`，不强制套用 Python SSA 命名规范

## Maintenance Rule

- 共享规范优先写入 `docs/ai-standards/`，不要把长篇规则重新复制回本文件
- 新增标准页时，同时在上方 **When To Read Which Standard** 表中加一行触发条件，保持入口可路由
