# 按服务名查询数据库

适用于本机登记的 MySQL 和 PostgreSQL。先运行 `zata-ops service list` 查名称。
在仓库内可用 `uv run zata-ops`。使用加密库时需安装 age，运行 `uv sync --extra vault`，
或在仓库根目录用 `uv tool install --editable '.[vault]'` 安装独立命令。

## 查询和导出

以下示例使用虚构服务名。SQL 包含业务数据时使用仓库外的 UTF-8 文件，避免写进命令历史。

```bash
zata-ops service show sample-db
zata-ops service test sample-db --table orders --table shipments
zata-ops service diagnose sample-db --table orders
zata-ops db tables sample-db
zata-ops db query sample-db 'SELECT 1 AS ok'
zata-ops db query sample-db --file ~/report.sql --limit 5000 --excel
zata-ops db query sample-db --file ~/report.sql -o ~/Downloads/orders.xlsx
```

- `db query` 只接受一条 SELECT，可用只读 CTE。默认 JSON 返回 columns 和 rows。
  默认最多 1,000 行，可以用 `--limit` 调至 100,000。结果中 `truncated=true` 表示只取了前一部分，导出也遵守这一上限。
  MySQL 显式 LIMIT 不得超过命令上限。需要完整的大表时请用稳定排序分批查询。
- `--excel` 在当前用户的 Downloads 下生成新文件，`-o` 可直接指定新 .xlsx 路径，父目录要已存在。
  不覆盖已有文件。长整数和 Decimal 输出为文本，二进制以十六进制表示。单元格文本不会执行公式。
- 查询使用数据库只读事务和 SQL 解析检查。只执行可信 SQL，使用最小权限账号。
  只读事务不能隔离外部函数的副作用或阻止高开销查询。查询结果不会自动脱敏，不要把导出或终端记录放进公开仓库。
- `db check` 仍只检查 S3。上述入口使用本机清单，不支持远端 OpenBao profile。
  默认目录为 `config/private`，也可用 `--private-dir` 或 `ZATA_OPS_PRIVATE_DIR`。传统文件模式在仓库内使用。

## 管理服务别名

已登记的数据库服务直接使用原服务名和关联密码。若已经通过 [凭据工具](private-secrets.md) 保存完整连接串，
用以下命令给它起一个方便输入的名称。第二个参数是凭据名称，不能输入密码或连接串。

```bash
zata-ops service alias list
zata-ops service alias add sample-db SAMPLE_DATABASE_URL --dry-run
zata-ops service alias add sample-db SAMPLE_DATABASE_URL
zata-ops service test sample-db
zata-ops service alias rename sample-db reports-db
zata-ops service alias set reports-db NEXT_DATABASE_URL
zata-ops service alias remove reports-db
```

所有变更命令支持 `--dry-run`。预览返回将得到的列表，`changed=false` 表示未写入。
`add` 仅创建新名称，`set` 仅重新绑定已有名称。两者都会检查连接串格式，不连接数据库。
`rename` 保留引用，`remove` 只移除别名。凭据、普通登记服务和数据库本身都不变。
每次实际写入前自动加密备份，失败则保留原配置。Vault 模式下读取连接串会留下访问记录。

命令维护私有目录中的 `database-aliases.toml`，示例如下。该文件只保存引用，不填真实连接串。

```toml
[aliases]
sample-db = "SAMPLE_DATABASE_URL"
```

凭据需包含协议、账号、密码、主机和库名。支持 mysql、postgres、postgresql，
可省略默认端口。特殊字符应做 URL 编码。不接受查询参数和片段，避免静默丢弃 TLS 等参数。
别名和凭据引用均不能与注册服务或其他别名冲突。别名仅供本页所列命令使用，不改变迁移、备份和旧脚本的服务解析。
`service list` 只检查引用，`service show` 对别名会解析当前连接串并显示不含密码的元数据，Vault 记录此次读取。

## 换账号或密码

```bash
zata-ops service update sample-db --credentials --table orders --table shipments
```

在交互终端输入账号，回车保留原账号，再隐藏输入两次密码。只更新本机保存的凭据。
先验证登录、目标库、SELECT 1 和每个指定表的读取权限，未指定表时不验证业务表。
保存前再次检查配置并自动加密备份。验证失败或备份失败时不会替换旧凭据。
连接串别名支持同时更换用户名和密码。普通登记服务在 Vault 中以同一事务更新两者，传统文件模式只能更换密码。
该入口不会执行远端改密或授权。

## 如何定位失败

失败时检查 JSON 中的 stage、reason、code 和 checks，命令返回非零退出码。
MySQL 的 1045 优先查登录账号及来源授权，1044 查选库权限，1142 查表权限。
PostgreSQL 在连接时选择目标库。诊断会另建一次 TCP 探测，解析多地址时与数据库会话可能落到不同地址。
代理环境变量和系统代理开关只表示存在配置，不证明数据库走了代理。
服务端看到的来源与本地地址可能经过 NAT。不要根据一次结果直接扩展白名单。
