# zata-ops 项目 Checks

先按[共享索引](../ai-standards/checks/index.md)筛选风险。以下是本项目常见入口，命中后按对应条目验证，结论写入本次任务或 PR。

## `src/zata_ops/db/_s3.py`

- [S3-001](../ai-standards/checks/storage/s3.md#s3-001) 调整备份或恢复的端点和寻址配置时，对照 `upload_file` 与 `download_file` 的目标桶和对象键。
- [S3-004](../ai-standards/checks/storage/s3.md#s3-004) 修改 `cleanup_old_backups` 时，用隔离数据核对保留期边界和恢复计划依赖的备份。

本仓库的同步脚本也会在默认列表展示共享规范。用 `just sync-template --list-all` 查看完整差异。

## 经验复用

项目特有约束留在本项目。有权共享、独立可复现的通用技术检查经脱敏去重后自动回传本地模板，并同步当前项目。 新增项目专属条目时使用 `scope: project`，按主题放在 `docs/checks/` 并更新本页和文档导航。
