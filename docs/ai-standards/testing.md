# Testing Standards

## Validation Is Mandatory

完成实现前，必须运行与改动范围相匹配的验证。

优先策略：

- 小改动跑最相关的 targeted tests
- 文档或规范改动至少跑一致性检查和 `mkdocs build`
- 后端行为变更跑对应的 `pytest`
- 会改变 API、CLI、前端流程、后台任务、持久化、启动或部署行为时，补充最高可行保真度的真实入口验证

## Realistic Validation

测试分层应覆盖“逻辑正确”和“真实入口可用”两件事。

常见层级：

- unit：验证纯逻辑、边界条件和错误分支
- integration：验证模块组合、存储适配、配置解析和跨层契约
- real entry：通过项目实际入口验证行为，例如 HTTP API、CLI、应用启动、worker job、migration、service composition root
- user flow：通过 Playwright 或等价端到端流程验证用户可见行为
- sandbox/live：仅在外部服务行为无法用本地替身证明时使用，且必须显式 opt-in

规则：

- 不要求所有变更都上 live 外部服务，但必须说明最高可行保真度是什么。
- mock 可以用于慢速、昂贵或不稳定依赖；关键边界本身需要尽量保持真实，例如路由、配置加载、序列化、数据库迁移或启动装配。
- 需要凭据、沙箱账号或外部服务时，验证命令必须用环境变量显式开启，并记录无凭据时仍需通过的 fallback 验证。
- PRD 或 planning 任务必须写明真实入口、mock 边界、数据/环境需求、命令或人工沙箱流程，以及该验证是否阻塞验收。

## Python Test Workflow

优先使用仓库现有命令：

- `just test`（本地 AST 纯增量测试，见下节「测试分层与本地纯增量」）
- `just test all`（本地手动全集 `-m ''`，含 slow / real_api / redis；通过后刷新提交标记）
- `just test-changed`（只跑与当前工作区改动相关的 AST 增量测试，不写提交标记）
- `uv run pytest ...`

验证架构和规范时，也常用：

- `uv run python hooks/shared/check_architecture.py`
- `uv run python hooks/shared/check_guidelines_consistency.py`
- `uv run mkdocs build`

## 测试分层与本地纯增量

本地 `just test` 与 `just test-changed` 共用 `scripts/shared/testing/test_tiers.py`（`classify_change_paths`）的 AST 反向依赖选集内核（策略版本 `ast-incremental-v2`）：用 Python 标准库 `ast` 扫描 `src/`、`tests/`、`scripts/`、`hooks/` 的静态 `import` / `from ... import` 反向依赖图，从工作区相对 `HEAD` 的变更路径做传递闭包，单次 pytest 批次执行命中的关联测试文件。

- **明确免测（`skip`）**：文档/图片等 `TEST_EXCLUDED_SUFFIX_PATTERN` 后缀、`mkdocs.yml` 仅改顶层 `nav`、或命中前端专项正则（`TEST_TIERS_FRONTEND_PATTERNS` 或默认前端路径规则）且无其他非免测改动时跳过 pytest；`just test` 在 lint 通过后写入带原因的提交标记。
- **可映射增量（`incremental`）**：直接改动的 `tests/**/test_*.py`、源码与测试辅助 `.py` 的 AST 反向依赖传递闭包、子目录 `tests/<subpkg>/conftest.py`、`alembic/`、`justfile*` / `.kedacode.toml` / `.github/workflows/`、`hooks/` 与 `scripts/` 的对应守卫测试。
- **未知影响（`full`）**：全局 Python 运行时配置（`tests/conftest.py`、`pytest.ini`、`pyproject.toml`、`uv.lock`、`.pre-commit-config.yaml`）、变更文件语法错误或无任何测试映射的新模块。本地 `just test` 不隐式回退固定核心名单：仓库存在 `tests/guards/` 守卫测试时运行守卫兜底并写入标记（第 5 行记录 `guards-fallback`）；无守卫测试时退出码 **2** 并提示执行 `just test all`。`just test-changed` 遇到未知影响直接退出码 **2** 并提示 `just test all`。
- **本地标记与快路径**：`.last_tested_commit` 前三行保持分支、HEAD、有效 test tree（与 `check-test-flag` 兼容），第 4 行绑定策略版本（`ast-incremental-v2`），第 5 行记录本次运行模式（`incremental` / `skip` / `guards-fallback` / `full` / `real`）。同树且策略版本一致时本地 `just test` 走快路径跳过 pytest；设置 `CI` 环境变量时禁用快路径并切回 `-v`。

守卫测试位于 `tests/guards/shared/`：

- `tests/guards/shared/test_test_tiers.py`：覆盖 AST 反向依赖闭包、相对/循环/删除导入、免测/未知分类、基线补拉回退与 Nightly 判定。
- `tests/guards/shared/test_tier_recipes.py`：守护 `justfile.shared` 共享测试命令参数与空选集/未知影响退出行为。

## 测试耗时与重复分析

- `just test-budget` 运行默认测试集，将结果写入 Git 忽略的 `.test-budget-junit.xml`，并汇总用例数和总耗时。用 `just test-budget .test-budget-junit.xml` 可重新读取报告，无需重跑测试。
- 未配置 `test-budget.json` 时，本地只显示统计结果。若需强制检查耗时上限，配置 `ceilings.seconds` 后运行 `uv run python scripts/shared/testing/check_test_budget.py --enforce-seconds`。缺少预算或耗时超限时，命令会失败。
- `just test-debt 10` 用 `jscpd` 扫描 `tests/`，列出重复最多的文件对。若已有 `.test_durations.json`，报告还会按耗时列出慢测试文件。缺少 `jscpd` 时会跳过重复检测，不能据此判断没有重复。

## Playwright Boundary

`tests/playwright-e2e/` 是**独立的 TypeScript/Node.js 包**。

规则：

- 包管理器使用 `npm`
- 不要对该目录强加 Python SSA 命名规则
- 先看 `tests/playwright-e2e/README.md` 的适配说明

常用命令：

- `just e2e-install`
- `just e2e`
- `just e2e smoke`
- `just e2e no-auth`

`just test` 会先执行 `SKIP=check-test-flag just lint --full`；当测试最终通过时，会同时刷新 `just test` 与 full lint 的本地通过标记。若代码有效 tree 未变化，后续 `just lint --full` 可以复用该标记走快速路径，但提交门禁仍会检查 `just test` 标记。

交付前建议：

- 日常迭代先跑 `just lint`，确认 staged 变更与真实 pre-commit hook 一致。
- 涉及复用边界、架构、AI 规范入口或重复风险时补跑 `just lint --reuse`。
- 普通本地交付运行 `just test` 和相关专项验证。文档受影响时运行 `uv run mkdocs build --strict`。PRD 归档、合并前或明确需要完整仓库检查时运行 `just lint --repo`。

## Change Recording

当任务带有 PRD 或 planning 记录时，记录实际执行的验证命令和结果。
