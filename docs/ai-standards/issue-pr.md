# Issue 与 PR 提交规范

人工提交和 Agent 发布前均按本页核对。标题采用 `类型: 中文摘要`，写清操作对象和预期变化。
按主要目的选择 `feat`、`fix`、`docs`、`test`、`refactor`、`ci` 或 `chore`，例如 `fix: 备份失败时返回非零退出码`。

公开标题、正文、评论、日志和截图都要脱敏。真实资产用 `<ENTRY_NODE>` 等占位符表示，
需要实际值时写“见私有清单”。不要粘贴凭据、私有配置或未经检查的命令输出。

## Issue

- 描述背景、目标和范围。缺陷给出最小复现步骤、实际结果与预期结果。
- 列出可观察的验收条件和验证入口，指出关键失败场景。例如，目标不可写时命令应返回非零退出码，且不报告成功。
- 已有 PRD 时保留 KedaCode 生成的 `PRD path:` 行。普通需求直接描述验证方法，无需编造 PRD 路径或机器标记。

## PR

- 有关联 Issue 或 PRD 时附链接。仅当合并会完整解决该问题时使用 `Closes #编号`，部分交付说明剩余工作。
- 说明变更原因、行为差异、影响范围与回滚步骤。纯文档改动说明是否影响运行行为。
- 按[测试规范](testing.md)记录实际命令、结果和脱敏证据。命中[共享检查](checks/index.md)或[项目检查](../checks/index.md)时附结论或引用已有记录。缺验证时说明原因与补验步骤。

## KedaCode 与 GitHub 模板

人工创建时使用 `.github/ISSUE_TEMPLATE/task.md` 和 `.github/pull_request_template.md`。
本仓库的 `.kedacode.toml` 启用从 PRD、简短需求生成 Issue，以及生成普通 Draft PR 正文。
生成时模板提供填写指引，标题和内容仍需复核。回退输出和聚合 PR 可能缺少上述字段，发布或转为正式 PR 前应补齐。
编辑时保留已有的人工作答、验证报告、机器标记和签核状态。模板本身不强制拦截提交。

2026-12-16 使用本机 KedaCode 0.13.0 核对了 `kc init --dry-run` 输出和模板发现逻辑。
升级后可用 `kc registry sync . --dry-run` 检查注册范围，用 `kc agent lifecycle list --json` 核对仓库身份和执行配置。
