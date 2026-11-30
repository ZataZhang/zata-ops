## 人审导航 / Human Review Navigation

| 核对项 | 本机证据和结果 |
| --- | --- |
| 修改历史及局部回滚 | 同目录的人审清单和五步终端实录。用户名从 `initial-user` 改为 `updated-user` 并回滚；密码版本保持 2。 |
| 私钥解锁与操作记录 | `rv-2-security.txt`。实际子进程审计、真实 macOS 和 Linux 剪贴板及拒绝交付负例。 |
| 加密备份和换机恢复 | `rv-3-recovery.txt`。双私钥分别恢复，同一归档截止序号 5、损坏文件被拒绝，原状态仍可查。 |

证据目录：`tasks/evidence/P1-FEAT-20261126-180503-local-encrypted-config-history/`。本机可用 `open tasks/evidence/P1-FEAT-20261126-180503-local-encrypted-config-history/human-review-checklist.md` 打开验收入口。全部使用临时目录、合成凭据及一次性测试密钥。

## 自动化验收

- macOS ARM64 当前 Python 全量回归 196 项通过，两个默认跳过的 OpenBao 场景已另行启用并在一次性 OpenBao／对象存储容器中通过。macOS 和 Linux Python 3.11 的真实加密快照均通过。
- Linux ARM64 最终 wheel 已独立安装，实际入口通过初始化和解锁。Linux Python 3.13 最终定向回归 65 项通过，覆盖加密库、凭据、Nacos、数据库角色、应用检查及部署入口。
- 无 SQLCipher 扩展的隔离环境可以加载根命令和 vault 帮助。严格文档构建及修改范围 Ruff 检查通过。
- PostgreSQL 角色命令三个契约测试通过。实际一次性 PostgreSQL 中，角色创建成功的正例可查询。本机事务失败时确实清理了新角色，库内没有残留服务。轮换确认旧密码有效或状态不确定的支路通过 SQL 边界模拟验证。
- 保护隐私的约定由真实目标目录负例与工作区扫描核对。私有配置与原始证据均由 Git 忽略，已安装运维 skill 指向仓库权威源。

## 最终场景与负例

- **rv-1**。真实终端 `private_services.py add` 隐藏输入，服务和新凭据共享同一个变更 ID。实际 CLI 可从空库创建服务器、部署目标和服务，受引用服务器拒绝删除；解除引用后可删除。覆盖同值、历史差异、局部回滚、恢复预演、迁移中断和双进程冲突。
- **rv-2**。真实 SQLCipher、age 与命令子进程；失败关闭、无终端、错误身份、审计写入失败、审计结果写入失败且子进程只启动一次。macOS 独立 font 剪贴板由系统工具读回。Linux 独立 X11 读回；没有显示会话时拒绝。错误身份保持专用剪贴板原值。
- **rv-3**。并发写入等待快照，归档捕获实际截止序号。20 个故障注入覆盖日志发布、四个文件移出及安装、提交点前后的全部边界，使用独立 CLI 验证库和附件一起留在旧状态或一起切换。还核对损坏归档及外层认证正常而内层密钥包损坏时，目标仍可读。旧预览被拒绝，新预览下 update 和 rollback 均提交。合并不会替换已有库组或同名附件。
- 基线源码中 `vault` 实际入口不存在。升级结果由新进程核对，未使用真实私有资料。

## 证据关联

最终工作区 SHA-256（公开项目源文件、测试、依赖和发布文档；不含 PRD 和证据本身）：`2a616acbcb44cc0b742b875af44da9f1aad52fcded6f0590c65b5f2eb5ce1f33`。

Linux 安装 wheel 的 SHA-256：`ee5090ceb90649fab1845bd1b33dcf737af35ff02dae3694f945e65baccbfac2`。

- `rv-1-history.txt` SHA-256：`9235298b0088d0f187c0fd63c5df7d35aae617f246e0ecd90563a8702e2b5c24`。
- `rv-2-security.txt` SHA-256：`aaf5b0d09d8c5113881694bf728d5593af1c4ff4ac27611435af4cebb7174420`。
- `rv-3-recovery.txt` SHA-256：`a0b25bdc3189123ba6f22ff152a54ed36379653226cca4089d851fbcf44cacdd`。
- `restore-fault-matrix.txt` SHA-256：`879db1e6fbb3678fed645820b436c8a4e37aa3460a6bfc8600c3e6da37796225`。
- `postgres-role-live.txt` SHA-256：`91f377a498b010f8c45d7a25c52721df7f151d4f16885d3125a6c54ee6d6cfe6`。
- `interactive-service-add.txt` SHA-256：`5a8ff7f26135941d1099c857ae43d8203e115a3170d50270a3e51e53e451f709`。
- `clipboard-wrong-identity.txt` SHA-256：`0ac0d26e0753895f346f3ec4f50bc7259cd395b4038ca6449dcea318112aa0b8`。
- `clipboard-no-display.txt` SHA-256：`b86645cc4ead4165471dcf86c0ce45e379c7de7b9b1ef87fad0e7b9a74a70eda`。
- `tampered-key-package.txt` SHA-256：`6d9d2dea640cb6d57ab09266eb89edc67db30db459906d4a55d242640307e879`。
- `restore-guards-and-empty-vault.txt` SHA-256：`7022f2c7d29e5aeb2dc229923accbf2c023159cc9069e8228c0568c7e38d4598`。
- `privacy-scan.txt` SHA-256：`86fdd1d0d96c6b795a20cbed325120ab5b6044f303cb33829a10e0dad5278f82`。
