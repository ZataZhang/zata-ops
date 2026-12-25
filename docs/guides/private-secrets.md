# 服务与凭据管理

服务位置和用途保存在 `config/private/services.toml`；密码、Token 和带凭据的连接串存放在
`config/private/secrets.env`。日常使用服务登记向导，自动保存二者的关联。
`config/services.example.toml` 是虚构示例；服务脚本和数据库迁移、角色管理命令会读取并校验此结构。
`config/secrets.env.example` 提供虚构凭据格式，并与服务示例中的 `password_env` 对应；
无需复制，登记向导会自动生成私有凭据文件。

凭据脚本采用本机明文 dotenv 文件，目录权限 `700`、文件权限 `600`，要求文件被 Git 忽略且未被跟踪。
这适合个人本机使用，不是加密保险库，也不是阻止同一用户或 Agent 读取文件的访问控制边界。

<a id="deployment-handoff"></a>

## 部署后的登记与交付

数据库日常查询、权限诊断和更新本机账号见[按服务名查询数据库](database-query.md)。

通过本项目部署或迁移服务、新增账号、轮换凭据，或修改已登记服务的入口时，交付包含对应私有记录的更新。
用户已授权的部署与变更范围内直接完成登记。用户明确指定存放位置时沿用其选择，并在清单中记录引用。
自动登记本机服务元数据时复用 `zata_ops.services` 的校验及写入函数，保留已有记录，修改前按约定备份。
开始部署前先确定凭据来源、初始化材料的落点及解密身份。显式使用远端 `--profile` 时，按
[远端运维清单与凭据](remote-operations.md) 维护清单与 `credential_ref`，短期登录会话按该流程传递。
以下为本机私有配置的收尾方式。

- 在 `servers.toml` 更新对应应用的部署位置与入口，在 `services.toml` 登记所属服务器、连接地址、用户名、
  登录方式、权限范围、已知有效期与凭据引用。已有字段以外的信息写入 `notes`。Token 登录的 `username`
  留空，在 `notes` 明确登录方式。登记当前使用初始 root token、个人账号或应用身份的实际状态。
- 当前使用的密码或 Token 通过下文的凭据工具保存到 Git 忽略的 `config/private/secrets.env`，并关联服务记录。
  部署流程已经取得的生成凭据可通过可信管道和 `--stdin` 保存，凭据值保持在进程或受限文件内。
  多字段初始化输出和解封材料加密归档到 `config/private/<服务类型>/<实例>/`，在服务备注中记录归档位置与解密身份引用。
  解密私钥单独保管，记录中只保留引用。上述私有文件纳入 `just private-backup` 的覆盖范围。
- 通过 `just service-show <名称>` 核对用户名、入口和 `password_configured`，再用登记凭据经服务的真实认证入口验证。
  无认证的服务验证其实际入口。记录验证结果和时间，无法验证的部分在交付中说明。
- 登记完成后生成包含本次更新的加密备份，并按[恢复指南](private-inventory.md#private-config-restore) 验证解密与归档读取。
  分别报告本机备份、异机副本和恢复私钥独立保管的实际状态，尚未完成的交接列入后续事项。

## 添加与查询服务

用户在本机终端执行：

```bash
just service-add
```

依次填写服务名称、类型、所属服务器、无凭据的 URL（可留空）、主机地址、端口、数据库名、
用户名和用途。已登记的服务器名称会显示出来，外部服务的所属服务器留空。
URL 可辅助填写主机和端口，拒绝含账号密码、查询参数或片段的 URL。
PostgreSQL、MySQL 和 Redis 预填常用端口。URL 不替代主机、数据库和用户名字段。

接着填写可选的凭据生命周期信息：权限范围 `scope`（如 `Viewer`、只读）、创建日期
`created_at`（默认当天）和过期日期 `expires_at`（不过期留空），日期格式均为 `YYYY-MM-DD`。
API Token 建议都填上，数据库密码通常只保留默认创建日期。

最后选择凭据来源：

- **新输入**：凭据名留空，随后隐藏输入两次该服务**已有的密码或 Token**。凭据名称自动生成，
  不需要用户记住；名称重复时拒绝覆盖。
- **关联已保存的凭据**：填写先用 `just secret-set` 保存的名称（例如按下游读取的环境变量名
  保存的 `GRAFANA_XXX_TOKEN`），不再重复输入。名称不存在或已关联其他服务时拒绝保存。

确认后保存。不会创建或修改远端账号，也不会测试服务连接。
无密码服务暂不支持此向导，可继续手动管理其元数据。

同一服务的多个 Token（例如分别给不同 Agent 使用、便于单独吊销）各登记为一条服务记录，
`username` 填对方系统中的账号名（如 Grafana service account），`notes` 写用途和轮换方法。

```bash
just service-list
just service-show main-postgres
just private-config-show
```

显示地址、端口、用户名、用途、生命周期字段及 `password_configured` 状态，不显示密码。
另附 `expiry_status`（`none` / `ok` / `expiring` / `expired`）与 `days_until_expiry`；
30 天内到期或已过期的凭据会在 stderr 打印提醒，stdout 的 JSON 保持可解析。
空清单会提示添加服务；非法配置的错误不会回显原始值。
仓库外可通过 [独立 CLI](cli-installation.md) 使用 `zata-ops service list/show` 查询。

`private-config-show` 会跨服务器清单、服务清单和 OpenSandbox 配置生成统一摘要，凭据只显示名称与配置状态。

按服务名称直接使用关联密码，例如为 PostgreSQL 客户端注入 `PGPASSWORD`：

```bash
uv run python scripts/diagnostics/private_services.py run --password-env PGPASSWORD main-postgres -- psql -h db.example.com -U app_user -d app -c 'SELECT 1'
```

省略 `--password-env` 时注入 `SERVICE_PASSWORD`。地址、用户名等仍需在客户端命令中明确指定，
脚本不会拼接带密码的 URL。执行行为和输出屏蔽规则与下方底层凭据工具相同。

保存前自动备份已有私有配置，单个文件采用原子替换，面向单用户串行操作。
两个文件不具备跨文件事务：若保存中途发生磁盘故障，密码可能已存入但服务未登记；
可用 `just private-restore` 预览并恢复备份，脚本不会输出密码。

## 底层凭据工具

只需要单独存储 Token 或完整连接串时使用以下命令；登记数据库优先用 `just service-add`。

用户在自己的交互终端执行：

```bash
just secret-set MAIN_POSTGRES_PASSWORD
```

按提示隐藏输入密码，不会显示或作为命令行参数传递。名称必须由大写字母、数字、下划线组成，
以字母开头；支持密码、Token 和完整连接串，不支持空值、多行值或 NUL。
重复设置同名凭据会更新其值。写入前自动复用现有私有配置备份，备份失败则停止；首次空目录无需备份。
写入采用临时文件替换，保留其他凭据。当前工具面向单用户串行操作，不支持并发编辑。

自动化可从受信任的凭据源通过管道传入：

```bash
trusted-secret-source | uv run python scripts/diagnostics/private_secrets.py set MAIN_POSTGRES_PASSWORD --stdin
```

需要新建随机密码时，直接生成并保存，值不显示：

```bash
just secret-generate MAIN_POSTGRES_PASSWORD      # openssl rand -hex 24，48 位十六进制
just secret-generate MAIN_POSTGRES_PASSWORD 32   # 指定随机字节数
```

同名凭据已存在时会被覆盖（覆盖前自动备份），只对尚未在远端使用的名称执行。

其中 `trusted-secret-source` 是占位命令，需要换成自己的凭据来源；不要用包含真实密码的
`echo`、命令行参数、聊天消息或工具调用文本。需要用户提供已有凭据时，由用户本机执行隐藏输入命令。
没有交互终端时默认输入失败，不会退回明文回显。

## 列出与使用

```bash
just secret-list
```

只列名称，不显示值。没有“打印密码”的 get/show 命令。
取出是把指定凭据直接注入子进程环境：

```bash
uv run python scripts/diagnostics/private_secrets.py run --env MAIN_POSTGRES_PASSWORD -- your-client-command
```

将 `your-client-command` 替换为能读取该环境变量的实际客户端命令；`--env` 可重复指定，
环境变量名称保持不变，不会自动变成数据库客户端专用变量。
运行前确认命令的操作范围，脚本会实际执行命令，无 shell 插值、无执行预览。
默认屏蔽子进程 stdout、stderr 和交互输入，只显示退出状态，并返回子进程退出码；输入/存储错误返回 `1`。
不直接使用 `.env` 的变量展开规则，密码中的 `${...}` 保持原值。

### 凭据命名约定：存的名字就是下游读的环境变量名

`--env` 注入时环境变量名保持不变，所以第三方服务的 API key 应直接按下游程序要读的名字保存，
例如 `OPENSANDBOX_API_KEY`、`E2B_API_KEY`。不要为同一个 key 另起内部别名再改名。
服务地址不进凭据库：已登记的服务器和应用地址用 `just private-config-show` 查看（应用清单的 `url` 字段）。
OpenSandbox 的 API key 应登记为 `OPENSANDBOX_API_KEY`（用户在本机终端运行
`just secret-set OPENSANDBOX_API_KEY`，Agent 不读取、不转述）；原先放在
`config/private/opensandbox/*/server.env` 的服务端副本仍用于部署，不受影响。

### 不要把管理员 key 留在会被复制的 `.env.local` 里

下游项目的 worktree 脚本通常会把仓库内所有 `.env*` 文件复制进新工作树（例如 freshai 的
`scripts/shared/worktree/create.sh`，keda 的 runner 就在这些工作树里运行 Agent）。
放在 `.env.local` 里的 key 因此会出现在每个新工作树里，被其中的 Agent 读到，
这与「管理员 key 不交给模型」相冲突。

- **默认做法**：key 只留在本仓库的 `secrets.env`，需要时用 `run --env` 注入子进程，不写进下游项目的任何 `.env*` 文件。
- **必须放进下游 `.env.local` 时**（例如本机开发服务要常驻读取）：由用户明确决定，并在使用该 key 的 PRD 或设计文档的风险一节记下「已知并接受」及日期；key 值不得出现在证据文件、日志、PR 评论和提交里。
- 服务地址不是密钥，可以放进下游 `.env.local`。
- 查某个下游项目是否会复制 `.env*`：`rg -n "\.env" <项目>/scripts/shared/worktree/`。

### 让下游项目使用凭据，并保留可核验的输出

默认屏蔽全部子进程输出，只显示退出状态。需要保留测试或命令的输出作为证据时，加 `--show-output`：
输出中出现的注入值会被替换为 `***`，其余文本原样保留；`--cwd` 指定命令的工作目录，
这样可以在另一个项目目录里运行命令：

```bash
uv run python scripts/diagnostics/private_secrets.py run \
  --env OPENSANDBOX_API_KEY --cwd ../freshai --show-output -- \
  env OPENSANDBOX_BASE_URL=https://sandbox.example.com OPENSANDBOX_LIVE=1 \
  uv run pytest tests/infrastructure/sandbox/test_sandbox_live.py -q
```

限制：只做**字面**替换。子进程若把值再编码（base64、URL 转义、拆分后输出）仍会泄漏，
所以只对可信命令使用；少于 8 个字符的凭据无法可靠屏蔽，`--show-output` 会直接拒绝运行。
这不是访问控制边界，也不阻止同一用户或 Agent 读取 `secrets.env` 文件本身。

只运行可信命令：目标进程能够读取注入值，仍可能写文件或通过网络发送凭据。
屏蔽输出用于减少意外回显，不是沙箱。诊断日志、报告、对话和命令预览中不得输出凭据。

## 查看本机凭据目录

`zata-ops secret list` 以 JSON 列出本机文件模式下的凭据名称和关联服务。文件模式没有逐条修订记录，`version` 和 `updated_at` 返回 `null`。`just secret-list` 继续显示名称列表。两个入口均只显示元数据。

加密库支持凭据版本、关联服务、交互复制和取用审计。解锁、复制和备份恢复流程见 [本机加密配置库](local-vault.md)。

## 备份

现有 `just private-backup` 会包含 `secrets.env`，历史备份可能保留旧密码；数据库迁移归档放在
`config/private/backups/` 下，不会被私有配置归档重复打包。
新归档使用 `age` 和 SSH 公钥加密，恢复需要对应私钥；历史 `.tar.gz` 归档仍为明文，
不会自动转换或清理。活动的 `secrets.env` 仍为明文，手动复制整个目录时需按凭据文件保管。
备份、提醒与恢复方式见[私有运维配置](private-inventory.md)。

## Nacos 配置来源

远端 text 配置按 dotenv 解析后，可复用同一注入执行机制。见 [Nacos dotenv 安全使用](nacos-env.md)。
