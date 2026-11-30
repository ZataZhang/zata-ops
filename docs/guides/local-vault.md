# 本机加密配置库

本机库使用 SQLCipher 保存服务器、服务、部署目标、凭据及其修订历史。首版支持 macOS 和 Linux。Windows 继续使用原有文件模式或显式远端模式。

## 安装与解锁

在仓库内运行 `uv sync --extra vault` 安装加密库依赖，并安装 `age`。本机库沿用 [私有备份的接收者与身份配置](private-inventory.md)。库使用随机数据库密钥，磁盘上只保存经接收者公钥加密的密钥包。已有匹配私钥即可解锁。把私钥及其加密副本与配置备份分开保管。

## 初始化或导入

在 Git 忽略的私有目录初始化空库：

```bash
uv run --extra vault zata-ops vault init
uv run --extra vault zata-ops vault status
```

有旧配置时，先预览，再显式执行迁移：

```bash
uv run --extra vault zata-ops vault migrate
uv run --extra vault zata-ops vault migrate --apply
```

迁移把旧文件内容导入为历史基线，切换前验证加密备份和库恢复。切换后清理四类旧活动源文件。出现 `cleanup_pending` 时，重新运行迁移应用以完成清理。其他私有附件仍按原方式保管。直接编辑旧文件不会更新库。

## 查看、修改与取用

| 操作 | 命令 |
| --- | --- |
| 查询一项历史 | `zata-ops vault history --kind service --name NAME` |
| 比较版本 | `zata-ops vault diff service NAME --from 1 --to 2` |
| 预览修改 | `zata-ops vault update service NAME --patch-file patch.json --expected-version 2` |
| 预览回滚 | `zata-ops vault rollback service NAME --to 1 --field username --expected-version 2` |
| 列出凭据 | `zata-ops secret list` |
| 交互复制当前值 | `zata-ops secret copy NAME` |
| 查询取用 | `zata-ops vault access-log --name NAME` |

创建、修改、删除和回滚均先预览，应用时添加 `--apply --write-guard GUARD`，其中 `GUARD` 取自该操作的最新预览。回滚保存新修订。回滚历史凭据还需要 `--confirm-local-secret-restore`，远端密码状态保持原样。

复制会在终端确认后先写入取用记录。系统剪贴板历史或同步可能保留内容。Linux 需要可用的 Wayland 或 X11 会话和对应系统剪贴板程序。程序注入继续使用现有凭据命令。同一系统身份下能访问私钥的进程也能解锁，本机审计记录工具内交付。

## 备份与换机恢复

使用 `just private-backup` 生成带历史截止序号的加密归档。先用 `just private-restore <归档路径>` 预览，核对后加 `--apply`。需要在隔离目标验收时，恢复脚本支持 `--private-dir <目录>`。

换机准备归档和任意匹配的私钥。同一把私钥打开外层归档并解封数据库密钥。手头只有口令加密的恢复私钥副本时，先用原口令取得恢复私钥。恢复后的当前状态和历史对应归档截止点，恢复前的写入预览会失效。
