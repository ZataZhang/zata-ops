# PRD: 本机加密配置库与变更历史

> ✅ **交付前置**：无上游任务依赖。结构化声明见 §8 Delivery Dependencies，那里是唯一事实源。

> ✅ **验收状态**：已验收。本行是 §9 Acceptance Checklist 的投影，那里是唯一事实源。

本文记录已在对话中同意的本机方案。实施和验收进度见 §13。Part A 用于核对使用体验与边界，Part B 用于实施。文中的新增命令、模块和验证产物以 §13 的实际进度为准；已有入口在 §5 单独列明。人工复选框留给用户，Agent 不代勾。

## Feature Overview (功能一览)

以下是 §10 Functional Requirements 的投影，那里是需求事实源；行为验收以 §1 样例为准。

- **拉仓库后在本机使用**（FR-1、FR-2）：安装依赖、初始化后即可离线管理清单与凭据，无需运行额外服务。
- **每次修改都能追溯**（FR-3、FR-4）：按对象查看时间、字段、版本及普通字段的修改前后值；相同内容重复保存不增加版本。
- **密码历史加密保留**（FR-5、FR-6）：密码变更显示版本，不回显正文；可列出已有凭据并按名称复制当前值；工具内取用和复制留下本机记录。
- **预览并恢复历史配置**（FR-7）：回滚形成新版本；本机恢复密码不会自动改变远端账号密码。
- **加密备份与换机恢复**（FR-8、FR-9）：备份包含一致的当前状态与历史；换机用对应的备份私钥解锁恢复。
- **现有入口接同一份数据**（FR-10、FR-11）：保留现有服务查询、凭据注入和备份入口；已迁移数据不会因解锁失败切回旧明文文件。
- **明确可恢复性与审计边界**（FR-12）：密钥独立保管，本机记录帮助追溯工具操作，不承诺抵御本机管理员删改。

# Part A · 人审层 (Review Layer)

## 1. Introduction & Goals

### Problem Statement

维护者经常修改服务地址、账号或密码，希望事后知道每次改了什么，并能找回修改前的配置。现有本机工具保存当前清单和密码，修改前会生成整份加密备份，但没有按对象查询的字段差异、版本列表和取用记录。服务登记还会分别写入凭据和服务清单，保存中途失败时可能只完成其中一项。

用户希望继续使用本机工具，不为配置管理维护一个常驻服务。仅能恢复整份旧备份，无法满足日常查看某一条配置历史的需求。

### Interpretation (解读回显)

**行为样例**

| 验证方式 | 输入 / 操作 | 期望观察到的结果 |
| --- | --- | --- |
| 👀 人审 + 自动验证 | 导入旧清单后，修改某服务的用户名和密码，重复保存相同内容，再把用户名恢复到旧版本 | 可查看用户名的前后差异和密码的版本变化；重复保存不增加版本；恢复用户名形成新版本且不改变密码；历史不显示密码正文。 |
| 🤖 自动验证 | 在私钥缺失或不匹配、数据库不可用或取用记录无法保存时，尝试查询已迁移配置或运行需要凭据的命令 | 操作失败并给出可处理的原因，不回退到旧文件，不回显凭据；凭据取用无法记录时不启动目标命令，已有配置与版本保持完整。 |
| 👀 人审 + 自动验证 | 在有写入的情况下备份，再在只配置对应私钥的新目录恢复；另用损坏归档尝试恢复 | 恢复后的当前配置与历史属于同一快照，用对应私钥解锁后可用；损坏归档不会覆盖原有配置；明确显示备份的历史截止点。 |

本表的有效行为逐字进入 §7.6 验收判据；修改某个行为单元格，就要同步修改对应验收判据。

**我默默定了这些**

- “每次改了什么”以经过工具成功保存的变更为单位；服务资料和关联密码可以作为同一次变更保存。
- 可查看服务器、服务、部署目标和凭据的历史；服务器里的应用记录随所属服务器版本保存。
- 新工具从迁移基线开始记录；已有备份仍可恢复，不据此编造过去的修改时间或操作者。
- 维护者可列出凭据名称、关联服务、当前版本和最后更新时间。需要手动登录时，可在本机用私钥解锁并交互确认，把选中的当前值复制到系统剪贴板。复制会留下审计记录，终端只显示结果。
- 时间使用统一时区存储并按本机时区显示，额外提供递增序号确定先后；本机用户名和调用来源只作追踪线索。
- 完整历史默认保留，不自动清除旧密码版本；备份份数的轮换与库内历史保留分开管理。
- 使用现有 age 备份密钥对。保管对应私钥即可换机恢复，无需单独设置配置库口令。
- 首要交互是终端。首版加密库支持 macOS 和 Linux。Windows 保留现有文件模式，在已有支持的环境中继续可用；遇到加密库时明确报告平台限制，不打开库或回退到旧文件。

**我理解为不做**

- 多人权限系统、强身份认证、跨机器自动同步和常驻管理服务。
- 对绕过工具的直接读库、日志删改、密码离开工具后的使用情况作完整审计保证。
- 自动修改远端账号密码，或把私钥、部署文件、所有应用运行时配置都迁入配置库。

我的理解是：用户可以在自己的电脑离线保存配置，查询每次成功修改的差异，并用独立保管的解锁材料恢复备份。已迁移对象只有一份活动数据源；修改失败不能留下半份新状态。密码历史始终加密，普通查询和差异输出不展示密码。对旧配置文件的直接编辑不会自动成为历史记录。

- [x] 我确认这段解读与行为样例准确表达了我的需求。

### What The User Gets

维护者能先看某个服务的修改记录，再比较两次配置；误改普通字段时可预览恢复结果。Agent 继续通过熟悉的命令查清单、使用指定凭据，每次工具操作有可关联记录。换电脑时，维护者导入加密备份并解锁即可继续查询当前配置与备份截止时已有的历史。

### Measurable Objectives

- 在没有 OpenBao、网络访问和后台进程的环境完成初始化、修改、查询历史、使用凭据与恢复。
- 同一操作更新服务和密码时，两者及历史一起成功或一起失败；重复提交相同内容不增加修订。
- 每条成功修改都能定位对象、变更序号、时间、修改字段及前后版本；普通输出不出现当前或历史密码。
- 已迁移配置无法解锁时，即使旧位置有可用明文副本也明确失败。
- 在独立进程和仅配置对应私钥的新目录恢复备份，可重现同一截止点的当前配置与完整库内历史。

## 2. Human Review Map (介入与风险地图)

### 配置和旧密码一起留历史，恢复操作也留记录

沿用已同意的方案：把服务器、服务、部署目标和凭据保存为可追溯的配置项，每项有历史版本，一次操作可以同时改变多个配置项。旧密码加密保留，日常查看只显示版本变化；默认不自动删除历史。服务关联密码和其他配置引用必须保持有效，删除仍被引用的对象会被拒绝。

迁移会先生成并验证加密备份，再导入、核对和切换。切换完成后清理这几类活动明文源文件。中途退出后重新运行时，工具会自动整理未完成的切换，再读取完整的旧状态或新状态。恢复旧备份会使此前的写入预览失效。历史备份继续按原策略保管。其他私有附件继续按原方式保管。恢复密码版本仅恢复本机保存的值，不会让远端服务自动接受旧密码，界面必须说明并要求显式确认。

```mermaid
erDiagram
    CONFIG_ENTRY ||--|{ REVISION : "拥有历史版本"
    CHANGE ||--|{ REVISION : "一次保存产生"
    CONFIG_ENTRY ||--o{ ACCESS_EVENT : "取用留下记录"
```

图中配置项就是一条服务器、服务、部署目标或凭据；历史版本保存那一次的完整内容，变更记录把同一次操作联系起来。

**请确认：** 是否按上述范围保留加密历史，并在验证迁移后切换活动数据源、清理对应明文文件？

- [x] 确认上述配置范围、历史保留、迁移和本机回滚边界；推荐，与对话中同意的方案一致。

**验收：** 空库可登记及删除配置，仍被引用的对象不能删除。修改、重复保存、局部回滚和中途失败分别得到准确的版本结果。迁移或恢复中断后只能读到完整状态，恢复前的写入预览失效。远端密码不会被恢复动作改变。

### 日常解锁、换机恢复和操作记录

- **日常解锁**。工具生成一把随机密钥来加密配置库，再用现有备份公钥保护这把随机密钥。按当前双接收者配置，本机 SSH 私钥和独立恢复私钥任选其一即可解锁。无需另设配置库主密码。
- **换机恢复**。准备加密备份和任意一把匹配的私钥。同一把私钥既能打开外层备份，也能解封里面的数据库密钥。如果手头只有用口令加密的恢复私钥副本，先用当初设置的口令取出恢复私钥，再恢复配置。私钥及其副本与配置备份分开保管。初始化和迁移切换前，工具会先用匹配私钥做一次实际恢复预演。
- **取用和复制**。工具先写入审计记录，再把凭据交给命令或写入剪贴板。前置记录写入失败就拒绝交付。手动复制只支持单条凭据的当前值，需要在终端确认。审计记录名称、版本、时间和结果。系统剪贴板历史和跨设备同步可能保留复制内容。
- **记录能说明什么**。记录能追溯工具交付了哪个凭据版本。同一系统账号下，人和 Agent 如果都能使用私钥，就都能解锁。终端确认用于防误操作。具备解密能力的人也可能绕过工具直接读取，工具无法记录这类读取。
- **平台范围**。加密库首版支持 macOS 和 Linux，Windows 继续保留现有文件模式。整个方案在本机运行。

**请确认**你接受用现有两把私钥任选其一解锁和恢复，以及上述复制、审计和平台边界。

- [ ] 确认按上述方式解锁、恢复和记录凭据取用。

**验收**。用两把临时测试私钥分别在新目录恢复同一份双接收者备份，均能读回同一份配置和历史。缺失或不匹配的私钥无法解锁，损坏归档不覆盖原配置。前置审计写入失败时，子进程和剪贴板都收不到凭据。

**自动门禁，不需要逐项人工审阅：** 现有命令契约回归、字段校验、事务与并发冲突、敏感输出检查、实际加密与恢复、文档构建由执行器验证。

**本次明确不涉及：** 新增网页、部署 OpenBao、替换远端权限与审计方案、自动管理远端账号密码。

## 3. Usage And Impact After Implementation

| 角色 | 进入方式与目标使用过程 | 对现有行为的影响 |
| --- | --- | --- |
| 本机维护者 | 初始化或预览旧配置迁移；保存修改后查历史和普通字段差异；预览回滚并确认应用 | 服务查询、隐藏输入密码、生成密码仍可使用；迁移后通过工具修改活动配置，旧文件不再充当活动源。 |
| 本机 Agent 与自动化调用方 | 通过原有清单查询和凭据注入命令工作；需要时附带任务标识查询关联记录 | 查询的业务字段、子进程退出码及现有输出屏蔽规则保持；无交互终端又没有可用解锁来源时明确失败。 |
| 备份与换机恢复操作者 | 用原有备份入口产生新归档，先预览再恢复；在新目录用对应私钥核对当前配置和历史 | 恢复前继续备份已有配置；新格式归档包含快照清单及截止序号；旧格式归档保留现有预览和恢复能力。 |
| CLI 维护者与集成开发者 | 扩展原有配置校验模型，把本机读写、历史与取用接到同一入口 | 纯解析函数继续供导入和离线校验使用；新本机写路径不能直接写旧文件绕过历史。 |
| 显式使用远端模式的操作者 | 继续按原有远端连接配置查询和运行任务 | 远端取密、策略、审计归档契约保持；不因本机加密库存在改变所选模式。 |

## 4. Requirement Shape

- **Actor：** 本机维护者、本机 Agent／自动化调用方、备份恢复操作者、CLI 维护者／集成开发者，以及显式使用远端模式的操作者。
- **Trigger：** 初始化或迁移、修改配置或密码、使用凭据、查询历史与差异、回滚、备份或恢复。
- **Expected behavior：** 无额外服务的离线配置管理；保存原子化、历史可查询、凭据不回显、备份可恢复、既有消费者有明确兼容行为。
- **Explicit scope boundary：** 三类运维清单和本机凭据进入加密库；只追踪工具内操作；不迁移应用运行时配置、不改变远端账号状态、不增加前后端服务。

# Part B · 执行器层 (Build Layer)

## 5. Repository Context And Architecture Fit

### Existing Path 与 Reuse Candidates

| 已有模块／入口 | 已确认现状 | 扩展或复用方式 |
| --- | --- | --- |
| `src/zata_ops/cli.py`、`local_cli.py` | Typer composition root；本机查询与显式 `--profile` 远端选择 | 新增本机 `vault` 命令组；保留现有 `config publish/rollback` 的远端含义。 |
| `inventory.py`、`services.py`、`deploy/targets.py` | 既有 Pydantic 模型、TOML 解析及目标解析 | 复用模型和纯解析；增加本机活动存储解析入口，不另建一套校验模型。 |
| `private_credentials.py` | dotenv 状态查询、原子写入、修改前备份；无读取审计 | 本机业务读写改接配置库；旧文件仅供明确的迁移／未迁移模式使用。 |
| `scripts/diagnostics/private_services.py` | 分别保存密码和服务记录，缺少跨文件事务 | 保留交互表单，提交时合并为一次库内变更。 |
| `scripts/diagnostics/private_secrets.py`、`credential_execution.py` | 隐藏输入、环境注入、默认屏蔽输出、可选字面脱敏 | 复用执行和屏蔽机制；交付凭据前记录准确的名称与版本。 |
| `private_config_backup.py` | 逐文件打包，内存中压缩，经 `age` 加密，保留最近 20 份 | 增加加密库的一致性快照，再复用归档、权限、轮换与提醒。 |
| `private_config_archive.py`、备份诊断脚本 | 恢复默认预览，应用前备份；支持按缺失路径 `--merge` | 新归档做格式／完整性／解锁校验及排他恢复；不得按文件拼接两份库。 |
| `db/_role_cli.py`、`db/_service_connections.py` | 数据库账号流程读取和修改服务、凭据，可能同时涉及远端状态 | 改接同一本机数据源，保留远端操作的补偿与失败报告。 |
| `remote_inventory.py`、`remote_cli.py`、`openbao.py`、`audit_archive.py` | 已有显式远端模式，归档检查点使用普通 SQLite | 本 PRD 不替换其数据源，也不把归档检查点当成本机密码库。 |
| `justfile`、`scripts/diagnostics/private_config_report.py` | 已有服务、凭据、统一摘要及备份入口 | 保留命令名，薄适配到包内实现；不复制历史逻辑。 |

### Architecture Constraints 与 Frontend Impact

- 当前实际业务包位于 `src/zata_ops/`，Python `>=3.11`，Typer、Pydantic、Rich、dotenv 均已存在。配置库采用这个包内的明确模块边界，不建立通用插件系统或四层应用框架。
- 已检查实际目录与包清单：本 checkout 没有可运行的 `frontend-admin/`、`frontend-public/` 或前端 `package.json`。`docs/architecture/system-design.md` 对迁移后端／前端的描述与当前文件树有差异，不能据此新增 Web 工作。本次 **No frontend impact**：用户交互全部通过已有 CLI，真实入口验证使用终端。
- 存储／加密模块不得导入 Typer 命令或 diagnostics 脚本；命令适配调用共享用例，共享用例复用现有解析与校验。避免 `private_credentials` 与备份模块相互调用造成递归解锁或循环导入。
- 公共仓库仅提交实现、虚构示例和脱敏说明；真实数据库、状态文件、锁文件、备份、证据原始输出均不得进入 Git。当前任务不读取真实凭据、不迁移真实配置。
- 现有工作区其他文档／skill 修改不属于本次 PRD，实施前重新检查 diff，不覆盖他人修改。

### Existing PRD Relationship

- 已检查 `tasks/pending/` 全部三份任务及 `tasks/archive/` 中相关历史。没有本机加密配置历史的重复 PRD，故新增本文件。
- `P1-SEC-20261123-222404-openbao-secrets.md` 负责显式远端清单、逐路径授权、独立审计归档，目前横幅为验证阻塞；本 PRD 负责本机离线模式，可独立实施，须回归共同 CLI 入口，不替代其远端验收或改写其状态。
- `P1-FEAT-20260612-144533-zata-ops-agent-terminal.md` 是下游 CLI 消费者；本次保持查询和执行契约，不以该交互终端的交付作为前置。
- `OPS-20261113-transmaster-compute-split.md` 是其他运维迁移，与本机存储无交付顺序依赖。
- 已归档的 `P1-FEAT-20260611-105500-tunnel-open-reuse-params.md` 的隧道参数历史不是凭据修订库，不扩展该 JSON 文件承载本次数据。

## 6. Recommendation

### Recommended Approach

建立包内本机配置库，用 SQLCipher 保存当前配置、完整修订、变更元数据和取用事件。保留现有 CLI 及解析模型，只有本机活动数据源切到库；TOML／dotenv 留作明确的旧格式导入接口。初始化与迁移均显式执行，普通查询不自动迁移。保留未迁移用户的文件模式，已迁移目录拒绝隐式降级、双写或把旧文件作为备用凭据来源。

SQLCipher 是满足整库加密的新依赖；现有 dotenv 和普通 SQLite 都无法提供这一能力。推荐通过可选依赖组 `vault` 安装 Python `sqlcipher3` 绑定；绑定和本机 SQLCipher 库的具体版本在安装验证后锁定进依赖文件。macOS 和 Linux 是新增库的验收平台；不承诺“只 git clone 就完成初始化”，实际步骤为安装运行依赖、初始化、提供解锁材料。原有无关 CLI 在未安装该 extra 时仍可加载。

### Proposed Solution Summary (实现机制)

维护者提供配置、现有 age 备份接收者及对应解密身份；系统不推断密码或远端账号状态。CLI 解析本机私有目录，选择文件模式或 SQLCipher 模式，按现有模型校验输入。配置项保存完整修订和当前版本指针，一次变更在单事务内更新所有涉及对象和历史。取用凭据先写入取用事件，再交给子进程执行器或本机剪贴板适配器。备份在协调锁内导出加密快照，复用 `age` 归档；恢复在隔离区域验证后切换。

不新增 HTTP 接口、守护进程、ORM、迁移框架、通用事件总线或独立审计服务。用少量有版本号的 SQL 迁移维护本机 schema；密码不做可供离线猜测的公开指纹，不在差异中输出秘密散列。

### Alternatives Considered

| 备选方案 | 不采用原因 |
| --- | --- |
| 继续明文文件，旁边追加变更日志 | 不能满足活动配置加密；服务与密码仍有跨文件事务缺口。 |
| 普通 SQLite，只加密密码列 | 账号、端点、备注及其历史仍暴露，密钥处理还要散布到业务字段。 |
| 在本机或远端部署 OpenBao | 不符合本次不维护额外服务的目标；现有显式远端模式继续独立存在。 |
| 用私有 Git 保存配置与版本 | 凭据历史、非交互注入和跨对象保存仍需额外实现，且需要额外管理泄漏与仓库同步。 |
| 迁移后同时写 TOML 和数据库 | 会产生两个权威源，直接文件修改无法保证历史完整。 |

## 7. Implementation Guide

This section is a living implementation guide based on current repository analysis. If implementation discovers additional affected files, hidden dependencies, edge cases, or a better path, update this PRD before proceeding.

### 7.1 Core Logic

**活动存储与范围。** 在选定私有目录新增 `vault.db` 和无秘密的 `store.json`，后者只含存储类型、库 UUID、格式版本、迁移状态和本次激活 ID。私有目录受现有 Git 忽略、权限、符号链接检查约束；打开库时比对 UUID，缺失、损坏、格式不兼容、解锁失败均失败关闭。不存在库也无标记时沿用文件模式；发现库、密钥包、迁移标记或不一致状态时不得自行退回文件模式。`--profile` 的显式远端选择优先并保持现有冲突检查。

只迁移 `servers.toml`、`services.toml`、`deploy_targets.toml` 的业务内容和 `secrets.env` 的凭据。嵌套应用随 server 对象保存，凭据引用保留当前 `password_env` 命名。SSH 私钥、OpenSandbox／应用运行时 dotenv、证书、快照、部署附件和其他私有文件继续按原流程保管和备份；不得宣称整个私有目录已加密。纯解析／显式示例文件校验保持文件接口；活动对象的查询、变更、使用必须经活动存储入口。

**最小持久化模型。**

| 表 | 关键内容与不变量 |
| --- | --- |
| `vault_meta` | 库 UUID、schema 版本、SQLCipher 格式标识；未知较新格式拒绝写入，升级前先备份。 |
| `config_entries` | 稳定对象 ID、kind、逻辑名称、当前修订 ID；kind 包含 server、service、deploy_target、credential；同 kind/name 唯一，删除保留墓碑。 |
| `config_revisions` | 对象 ID、对象内递增版本、change ID、完整校验后 payload、是否删除；旧修订不可被正常修改命令覆盖。 |
| `config_changes` | 全局递增序号、随机 change ID、UTC 时间、本机 UID／用户名、工具来源、可选调用者标签和原因、动作、回滚来源；标签标为自报，不当作认证身份。 |
| `credential_access_events` | 事件 ID、时间、对象与确切修订、会话／操作 ID、动作和结果；不保存凭据正文、数据库密钥、完整 argv、环境或可能含秘密的自由文本。 |

业务有效性沿用现有模型，新增字段变更白名单；`name`、kind 和 ID 不允许通过普通 patch 改动。导入中的重命名视作明确的删除／新增并展示影响。删除被 service 或 deploy target 引用的对象必须拒绝，除非同一次原子变更同步修改引用。普通字段也可能被误填成秘密：密码／Token／带凭据 URL 必须走 credential；自由文本需提示不能放秘密，不承诺自动识别所有秘密。

**保存与历史。**

1. 解锁并验证库身份，校验对象和最终引用关系；配置或凭据变更前先成功创建当前加密备份，备份失败停止。备份由最外层用例负责一次，底层事务不递归调用备份；单独追加取用事件不触发整库备份。
2. 使用同一目录的操作锁协调写入、迁移、快照和恢复；数据库使用外键、明确事务及预期版本检查。首版使用回滚日志模式和内存临时存储，避免直接打包活动数据库。
3. 在写事务内比较当前规范化内容；相同值不生成修订。并发使用相同预期版本时仅一方成功，另一方返回版本冲突；不得丢失更新。写入预览返回不含秘密的 `write_guard`，绑定当前激活 ID、操作类型、对象标识和确切当前修订 ID（新建时绑定该名称的缺失或墓碑状态）。应用在持锁后的事务内校验 guard、预期版本及最终引用；条件变化返回冲突。每次实际激活恢复库都生成新的激活 ID，归档中的 ID 不沿用；跳过库组的 merge 不改变激活 ID。
4. 非空变更一次提交 `config_changes`、全部新修订和当前指针；同一次登记服务／密码必须复用一个事务。提交前故障回滚，提交后用新进程可见；单调序号确定顺序，不依赖系统时钟单调性。
5. 变更历史展示对象、时间、操作来源、字段路径和前后版本；分页并支持对象、序号区间过滤。普通字段展示前后值，credential 及敏感路径始终输出“已更新”和版本号，不提供通用密码打印或明文全库导出命令。

**对象新增与删除。** 新建空库后，通过 `vault create` 登记服务器、服务和部署目标；嵌套应用通过所属服务器写入。现有 `service-add` 仍可一次提交服务与新凭据，凭据新增仍用现有隐藏输入或生成入口。 `vault delete` 支持四类对象，预览列出引用，应用在同一事务复核引用并写墓碑。普通新建不能覆盖同名活动对象。预览明确标示同名墓碑，应用复用原对象 ID 并继续递增修订。凭据正文不得进入创建文件或输出。既有入口无需新增参数，已迁移模式由共享用例在交互前捕获激活 ID 与受影响对象状态，在提交时复核；无需等待交互的写入可在同一锁持有期内捕获并提交。

**解锁与密钥。** 初始化用系统安全随机源生成 32 字节数据库密钥，通过经实测的 SQLCipher raw key 接口使用。复用已有 age 备份接收者与身份配置，以 `age` 把数据库密钥包裹为 `vault.key.age`。私钥留在配置目录和备份之外。解封只通过受控进程管道回到内存，密钥正文不可进入 argv、环境、日志、磁盘暂存或交互输出。缺少包裹文件、身份不匹配、age 不可用或实际库验证失败时拒绝打开。支持范围沿用现有 age 备份身份类型，以恢复预演验证能否实际使用。身份自身的口令仍由 age 处理，无交互且无法解封时明确失败。

启动实际验证 `cipher_version` 非空，执行实际 schema 查询并核对库 UUID。包裹文件与库、标记作为一组切换和恢复，备份保存同一组的校验摘要。初始化和迁移切换前，以真实归档读回验证同一解密身份可打开外层和数据库密钥包。备份外层使用与数据库密钥包一致的接收者集合，创建库时记录接收者配置摘要，接收者配置变动时拒绝发布新归档并报告原因。多个接收者时，任一匹配私钥都可解锁，初始化及迁移预览须说明。如果只保留了用口令加密的私钥副本，先用该副本的口令取得匹配私钥，再按常规流程恢复。该口令仅用于打开私钥副本。恢复指南说明这一流程，私钥和私钥副本均独立于配置备份保管。

**取用审计。** 元数据查询与凭据实际取用分开。每次运行只提取请求的凭据；多条取用分别关联修订并在交付前持久化记录，全部可用且记录成功后才启动子进程。交付事件含义是“交付给命令”，不声称目标认证或人眼查看成功；运行结束另记结果，崩溃留下待完成事件，不伪造成功。记录保存失败时不交付值；执行后无法保存结果时明确“结果记录未完成”，避免自动重试目标。解锁失败在库外仅报脱敏错误，不能声称已写入无法打开的审计库。已有 `credential_execution` 的输出关闭、最短脱敏长度、可信命令限制和子进程退出码约定保留。

**凭据列表与手动复制。** `zata-ops secret list` 从活动数据源列出名称、关联服务、当前版本和最后更新时间。文件模式沿用现有名称与服务关联解析，版本和更新时间标为不可用。`just secret-list` 委托给 `zata-ops secret list --names-only`，保持既有名称列表与退出码契约。列出元数据不产生取用记录。

`zata-ops secret copy NAME` 仅支持已激活的加密库、交互控制终端及可用的本机系统剪贴板。每次以配置的私钥解锁，并在控制终端明确确认复制。私钥自身需要口令时，沿用 age 的交互解锁；确认动作不构成额外身份验证。选取一条当前修订，在交付前持久化含名称、确切修订、时间及操作 ID 的复制事件，写入剪贴板后追加结果。终端、日志和审计只记录元数据与脱敏结果，凭据不进入命令参数、环境或临时文件。文件模式、无交互终端、私钥缺失或不匹配、无可用剪贴板或无法写入前置事件均明确失败；写入剪贴板后无法保存结果时，报告结果记录未完成并避免自动重试。Linux 无可用桌面剪贴板会话时明确报错。首版仅逐条复制当前值；系统剪贴板历史或跨设备同步可能保留内容，成功结果须提示这个边界。

**历史回滚。** 预览显示待恢复字段、依赖和受影响对象，默认不写入；普通配置按字段选择恢复，凭据只能整条恢复。应用必须带当前预期版本，写成新的修订并记录来源，历史不能倒带。恢复旧凭据须额外确认 `--confirm-local-secret-restore`，明确输出 `remote_state_not_changed`；工具不连接远端测试或变更密码，用户需走实际服务的轮换流程。远端账号管理命令仍按原补偿流程操作，不能把远端变更和本机事务宣称为原子；远端成功而本机落库失败须报告状态不确定和恢复步骤。

**迁移与中断恢复。** 默认预览现有文件的对象数、校验问题、凭据关联和待清理的相对路径，不打印值。应用前备份旧私有目录并验证归档；在受限目录建立加密暂存库，导入基线、复核对象／引用完整性与凭据可取用性，再按下述切换协议提交；若发现旧活动源，`vault init` 提示使用迁移入口。重复迁移同一批内容不制造基线或覆盖新版本。切换前失败保留旧活动源；切换后若旧源清理失败，记录 `cleanup_pending`，活动读取仍只用新库，下一次操作明确提示并可重入完成。不得在此状态报告迁移完全成功。清理范围仅为上述四个源文件，不跟随链接，不把“删除文件”描述成对 SSD 的安全擦除。历史备份不批量转换或删除。

**切换与中断恢复协议。** 初始化、迁移和恢复使用同一私有目录协调锁。所有活动消费者在读写前获取该锁并检查切换记录，数据库连接持锁至关闭；旧模式写路径也参与协调。使用同文件系统的私有暂存区和持久化切换记录，记录受影响路径、原路径是否存在以及回滚位置。先完整准备并验证新库，再持久化记录，之后按记录安装新文件并保留旧文件。每次替换同步受影响的目录，先确保所有新文件持久化，再原子替换切换记录为已提交状态并同步其父目录，此状态是唯一提交点。恢复的库、标记与本次恢复涉及的普通附件遵守同一协议；协调锁在切换期间禁止新消费者读到中间状态。

新进程在锁内先处理记录。提交前中断则按记录恢复原文件与缺失状态；提交后中断则验证并继续已提交状态的清理。两条路径均可跨进程重入，清理完成前保留相应恢复材料。迁移清理四个旧源只发生在提交后。记录损坏或无法安全恢复时报告明确错误并保留现场。协调锁、切换记录和暂存路径不归档，也不接受归档覆盖。

**Windows 平台契约。** Windows 继续使用已有文件模式与显式远端入口。Windows 遇到库、密钥包、标记或未完成切换记录时，通过活动源解析报平台不支持；在不修改目标的前提下拒绝加密库初始化、迁移及新格式库恢复应用。显式且可用的远端模式遵循既有契约。原生支持需独立验证 Windows 安装、控制终端与管道分离、age 身份解锁、ACL 与重解析点处理、进程锁、打开文件时的替换行为，以及真实 age 备份和跨平台恢复。本 PRD 的 macOS／Linux 证据不能计作 Windows 原生支持。

**备份、恢复与合并。** 持有协调锁，以 SQLCipher 支持的导出机制向已设置密钥的目标生成一致性加密快照，核对内容、完整性和截止序号；实现优先验证 `sqlcipher_export()` 的真实驱动路径，任何替代快照方式都必须保持目标加密。禁止生成明文中间库或直接复制正在写入的主库。归档清单含格式／库 ID／schema／快照截止序号／文件摘要，不含密码，`age` 层继续覆盖快照和其他私有附件。

恢复默认只预览；应用前排他锁定、备份现状，在暂存区解密外层归档、用同一解密身份解封归档内的数据库密钥并验证内层快照与引用后再切换。损坏、错误密钥、较新不支持 schema 或无法备份时保留原状态。整库灾难恢复只能恢复到快照截止点，不能声称保留快照后的全部历史；在恢复后追加来源事件，恢复前历史可从恢复前归档找回。

`--merge` 继续对普通附件按缺失路径导入；目标无本机库时，库、密钥包及其标记作为一组导入；目标已有本机库时整个库组跳过并明确报告，绝不把另一份库内对象逐项合并。混合新库和旧活动四文件的归档必须先归类：不得在已迁移目录恢复／合并旧活动源来隐式回退；需要旧格式时用隔离目录恢复后走显式迁移。现有 legacy `.tar.gz` 仅继续被识别为明文旧归档，不自动转换。

### 7.2 Change Impact Tree

以下为起始清单，遗漏的真实消费者由 §7.4 搜索补齐；新增路径均为拟议。

```text
.
├── Storage / use cases
│   ├── src/zata_ops/vault/store.py [新增]
│   │   【总结】封装 SQLCipher 连接、schema、事务、修订和加密快照，拒绝明文驱动。
│   ├── src/zata_ops/vault/operations.py [新增]
│   │   【总结】实现保存、差异、回滚、取用及迁移用例，统一校验与备份顺序。
│   ├── src/zata_ops/vault/unlock.py [新增]
│   │   【总结】处理 age 私钥解封和数据库验证，数据库密钥仅在内存中使用。
│   ├── src/zata_ops/private_store.py [新增]
│   │   【总结】解析目录活动存储与模式冲突，向既有模型提供当前对象。
│   ├── src/zata_ops/private_credentials.py [修改]
│   │   【总结】把已迁移目录的凭据状态、保存和删除接入配置库，保留旧格式导入。
│   ├── src/zata_ops/private_config_backup.py [修改]
│   │   【总结】先取一致性加密快照再归档，复用 age、权限、轮换和提醒。
│   └── src/zata_ops/private_config_archive.py [修改]
│       【总结】按库组校验和切换恢复，落实 merge 边界与恢复失败保护。
├── Models / consumers
│   ├── src/zata_ops/inventory.py / services.py / deploy/targets.py [修改]
│   │   【总结】保留纯解析模型，为活动对象加载与引用校验提供共享接点。
│   ├── src/zata_ops/local_cli.py / app/cli.py / deploy/cli.py [修改]
│   │   【总结】本机查询与目标解析统一读活动存储，保持远端分支契约。
│   └── src/zata_ops/db/_service_connections.py / _role_cli.py [修改]
│       【总结】让服务与凭据变更共用库事务，保留真实远端失败与补偿语义。
├── CLI / scripts
│   ├── src/zata_ops/vault/cli.py / __init__.py [新增]
│   │   【总结】提供初始化、迁移、变更、历史、差异和本机回滚命令组。
│   ├── src/zata_ops/secret_cli.py / vault/clipboard.py [新增]
│   │   【总结】提供凭据列表及手动复制入口，封装系统剪贴板写入。
│   ├── src/zata_ops/cli.py / config.py [修改]
│   │   【总结】挂载本机 vault 与 secret 命令并复用私有目录选项，保持远端 config 契约。
│   ├── scripts/diagnostics/private_services.py / private_secrets.py [修改]
│   │   【总结】保留交互和执行入口，改为调用包内活动存储用例。
│   ├── scripts/diagnostics/private_config_report.py / private_config_backup.py [修改]
│   │   【总结】摘要展示活动模式与清理状态，恢复脚本接受隔离目标目录。
│   ├── scripts/diagnostics/check_inventory.py / format_inventory.py [修改]
│   │   【总结】区分活动库校验与显式离线文件格式化，不写回旧活动文件。
│   └── justfile [修改]
│       【总结】维持现有入口并透传活动存储参数，不手改共享 justfile。
├── Dependencies / privacy
│   ├── pyproject.toml / uv.lock [修改]
│   │   【总结】锁定经过安装验证的 vault 可选依赖，基础 CLI 无 native 库也可加载。
│   └── .gitignore [修改]
│       【总结】在现有私有目录忽略规则上补齐原始验证产物忽略，仅允许脱敏报告。
├── Tests
│   ├── tests/test_local_vault.py / test_local_vault_history.py [新增]
│   │   【总结】验证真实加密、事务回滚、修订、同值保存与并发冲突。
│   ├── tests/test_local_vault_migration.py / test_local_vault_backup.py [新增]
│   │   【总结】验证旧配置迁移、中断重入、快照与只配置对应私钥的换机恢复。
│   ├── tests/test_private_secrets.py / test_private_services.py [修改]
│   │   【总结】对文件和库模式运行真实脚本契约与凭据取用记录回归。
│   └── tests/test_private_backup_encryption.py [修改]
│       【总结】回归 age、旧归档、恢复前备份及库组 merge 边界。
└── Docs / instructions
    ├── docs/guides/local-vault.md [新增]
    │   【总结】说明安装、解锁、版本查询、本机回滚、恢复及审计边界。
    ├── docs/guides/private-secrets.md / private-inventory.md / cli-installation.md [修改]
    │   【总结】区分旧文件、本机加密库与显式远端模式，更新备份恢复方式。
    ├── docs/ai-standards/index.md / AGENTS.md / config/README.md [修改]
    │   【总结】把已迁移对象的操作规范指向统一工具，避免 Agent 直接改旧文件。
    ├── skills/zata-ops-operations/SKILL.md [修改]
    │   【总结】在仓库权威源同步活动存储的查询、取密、修改和恢复指引。
    └── mkdocs.yml [修改]
        【总结】注册本机配置库指南并保留远端指南入口。
```

安装 skill 的同步须遵守全局权威源规则；实施时先核对该仓库 skill 与本机安装副本的来源，不只修改安装副本。本次仅生成 PRD，不修改它们。

### 7.3 Risk Classification Register

| change point | tier | decisive dimension/override | intervention | oracle/gate |
| --- | --- | --- | --- | --- |
| schema、跨对象保存、迁移与历史回滚 | R3 | 持久化迁移、凭据历史与正确性关键事务 | 人工确认 §2 第一个决定；执行器真实事务与迁移验证 | rv-1；新增库测试及故障／并发负例 |
| 私钥解锁、取用留痕与不降级 | R3 | 凭据暴露、交付前记录和信任边界 | 人工确认 §2 第二个决定；实际加密与拒绝交付验证 | rv-2；原有凭据执行测试 |
| 一致性快照、恢复及库组合并 | R3 | 错误备份或恢复可造成永久丢失 | 上述两个决定共同覆盖恢复边界；执行器新目录恢复 | rv-3；原有备份测试 |
| 既有命令的字段、退出码与远端分支 | R2 | 跨模块兼容；已无额外产品取舍 | 执行器加契约回归，纳入上述真实场景 | rv-1／rv-2 的契约子断言及相关现有测试 |
| 帮助、指南与导航 | R1 | 可逆文档与命令发现 | 执行器门禁 | CLI help、文档一致性检查与严格构建 |

Scope Cohesion：三个高风险部分分别需要存储、访问、恢复证明，但共同组成用户同意的一个本机替代路径。拆开交付会出现已清理旧源但不能恢复，或有新写入口却没有历史的窗口；本 PRD 完整交付，不把迁移、加密、恢复或消费者切换留作后续阶段。全证据链限制为三个场景，普通回归不另增大场景。

### 7.4 Executor Drift Guard

实施前后运行以下搜索，逐一分类实际消费者；保留命中可用于解析、示例和明确旧格式路径，不能用“零命中”破坏合法导入。禁止仅修改 `service show` 后就声称全部入口已切换。

```bash
rg -n 'secrets\.env|servers\.toml|services\.toml|deploy_targets\.toml' src scripts justfile docs/guides docs/ai-standards AGENTS.md skills
rg -n 'dotenv_values|load_inventory|load_services|load_deploy_targets|store_secret|remove_secret|write_services_config' src scripts
rg -n 'PRIVATE_DIR_ENV|DEFAULT_PRIVATE_DIR|ACTIVE_PROFILE|remote_client' src/zata_ops
rg -n 'create_backup|restore_backup|--merge|copy-reminder' src scripts tests justfile
rg -n 'vault|private_store|credential_access_events' src tests docs justfile pyproject.toml
git status --short
```

重点检查 `db/_role_cli.py`、`scripts/diagnostics/private_config_report.py`、应用检查、部署目标加载、清单检查／格式化，以及单独安装后的包内入口。发现其他直接文件写路径时补入变更树和验收；无法接通就明确报不支持，不能静默绕过历史。技能、文档中的直接编辑指导同步变更。依赖 native 库失败时先检查绑定加载位置和 `cipher_version`；禁止以普通 `sqlite3` 降级。

### 7.5 Flow or Architecture Diagram

```mermaid
flowchart TD
    A["现有 CLI / diagnostics"] --> B["显式模式和私有目录解析"]
    B -->|"远端 profile"| C["已有 OpenBao 流程"]
    B -->|"未迁移"| D["已有文件模式 / 显式迁移"]
    B -->|"本机库"| E["age 私钥解封随机数据库密钥"]
    E --> F["校验模型与配置库用例"]
    F --> G["加密备份成功"]
    G --> H["一次事务：修订 + 当前指针 + 变更"]
    F --> I["取用事件持久化后交付指定凭据"]
    H --> J["SQLCipher 加密数据库"]
    I --> J
    J --> K["一致性加密快照"]
    K --> L["age 归档与独立恢复材料"]
    L --> M["隔离校验后恢复；新进程读回"]
```

详细 ER：

```mermaid
erDiagram
    CONFIG_ENTRIES ||--|{ CONFIG_REVISIONS : versions
    CONFIG_CHANGES ||--|{ CONFIG_REVISIONS : groups
    CONFIG_REVISIONS ||--o{ CREDENTIAL_ACCESS_EVENTS : references
    CONFIG_ENTRIES {
        text entry_id PK
        text kind
        text logical_name
        text current_revision_id FK
    }
    CONFIG_REVISIONS {
        text revision_id PK
        text entry_id FK
        integer revision_number
        text change_id FK
        text payload
        boolean deleted
    }
    CONFIG_CHANGES {
        integer sequence PK
        text change_id UK
        text occurred_at_utc
        text actor_uid
        text source
        text operation
        text restored_from_revision
    }
    CREDENTIAL_ACCESS_EVENTS {
        text event_id PK
        text revision_id FK
        text operation_id
        text action
        text outcome
    }
```

ER 为拟议约束，schema 迁移需覆盖当前指针与修订的延迟校验／插入顺序，不引入外键悬空窗口。`vault_meta` 为单库元信息，省略于关系图。

### 7.6 Realistic Validation Plan

最高保真度是**真实已安装 CLI／diagnostics 子进程 → 真实 SQLCipher → 真实磁盘提交 → 新进程查询 → 真实 age 归档 → 新目录恢复**。全部使用临时隔离 Git 工作目录及运行时生成的合成数据，不触及真实配置或服务。安装验证分别覆盖 macOS、Linux 的 Python 3.11 与实施时项目当前 Python；私钥解封与备份恢复使用真实 age 和独立临时身份。

以下为目标产品契约。已实现的文件模式列表入口及其验证见 §13。

| 命令 | 契约 |
| --- | --- |
| `zata-ops vault init`、`vault status` | 初始化生成随机数据库密钥并使用现有 age 接收者包裹；status 只报模式、库标识、schema、解锁来源是否可用、清理状态。 |
| `zata-ops vault migrate [--apply]` | 默认预览四类旧源；应用包含备份、导入、验证、切换、清理，可重入。 |
| `zata-ops vault create KIND NAME --input-file PATH [--apply --write-guard GUARD]` | 默认预览，支持 server、service、deploy_target；输入为完整的非秘密对象，凭据用引用表示，应用核对名称状态。 |
| `zata-ops vault delete KIND NAME --expected-version N [--apply --write-guard GUARD]` | 默认预览，支持四类对象；引用存在时拒绝，应用核对 guard 后写墓碑。 |
| `zata-ops vault update KIND NAME --patch-file PATH --expected-version N [--apply --write-guard GUARD]` | patch 文件只支持非秘密字段；默认预览；应用必须核对版本，非法字段拒绝。 |
| `zata-ops vault history [--kind KIND] [--name NAME] [--after SEQUENCE] [--limit N]` | 输出有界分页历史和继续游标，机器 JSON 与可读终端均不暴露秘密。 |
| `zata-ops vault diff KIND NAME --from N --to N` | 普通字段精确差异；秘密仅版本与变更状态。 |
| `zata-ops vault rollback KIND NAME --to N [--field FIELD] [--apply --expected-version N --write-guard GUARD]` | 默认预览；字段白名单；秘密恢复需要额外确认，形成新修订。 |
| `zata-ops vault access-log [--name NAME] [--after EVENT] [--limit N]` | 查询本机取用事件，明确自报来源与实际系统用户的区别。 |

| `zata-ops secret list [--names-only]` | 显示名称、关联服务、当前版本、最后更新时间；兼容选项只显示名称。 |
| `zata-ops secret copy NAME` | 用配置的私钥解锁并在控制终端确认，将一条当前凭据复制到本机系统剪贴板，终端只显示脱敏结果。 |

上述本机命令复用 `ZATA_OPS_PRIVATE_DIR` 并支持 `--private-dir`；与 `--profile` 同时使用明确拒绝。现有 `just secret-set/generate/list`、`service-add/list/show`、`private-config-show`、`private-backup/restore` 和脚本 `run --env` 继续使用；恢复脚本补充 `--private-dir` 以支持安全隔离验证。新增写命令成功为 0、校验／锁定／版本冲突为 2、I/O／加密／备份失败为 1，输出稳定脱敏 reason；已有命令的退出码及子进程透传契约不强制改成新约定。

实施前在证据目录 `scripts/` 写隔离场景脚本，先跑缺少新入口的红例；脚本负责临时目录、合成清单、受限 patch 文件、复制确认的控制终端交互与临时 age 身份；写入先执行实际预览并捕获 guard，再传给应用命令，不将秘密拼入 argv 或工具调用。它们是验证产物，不进入代码 diff。下列 `real_entry` 为场景实际调用的产品入口，不是用 pytest 或内部 helper 代替用户入口。失败注入仅在测试边界、临时目录权限或子进程终止实现，不给产品增加故障开关。

```yaml
- id: rv-1
  behavior: "导入旧清单后，修改某服务的用户名和密码，重复保存相同内容，再把用户名恢复到旧版本"
  reviewer: human
  real_entry: "uv run zata-ops vault migrate; uv run zata-ops vault migrate --apply; uv run python scripts/diagnostics/private_services.py add; uv run python scripts/diagnostics/private_secrets.py set EXAMPLE_TOKEN --stdin; uv run zata-ops vault update service example-service --patch-file synthetic-patch.json --expected-version 1 --apply --write-guard \"$UPDATE_GUARD\"; uv run zata-ops vault history --kind service --name example-service; uv run zata-ops vault diff service example-service --from 1 --to 2; uv run zata-ops vault rollback service example-service --to 1 --field username --expected-version 2 --apply --write-guard \"$ROLLBACK_GUARD\""
  expected: "可查看用户名的前后差异和密码的版本变化；重复保存不增加版本；恢复用户名形成新版本且不改变密码；历史不显示密码正文。"
  mock_boundary: "清单与秘密为合成输入；远端数据库账号操作可在现有测试边界替身。CLI、事务、加密、迁移、历史与磁盘提交必须真实；增加同次服务/凭据保存、故障回滚及双进程版本冲突子场景。"
  tier: R3
  test_layer: e2e
  required_for_acceptance: true
  presentation: "tasks/evidence/P1-FEAT-20261126-180503-local-encrypted-config-history/rv-1-history.txt；纳入同目录 human-review-checklist.md，展示合成用户名前后值、密码已更新、同值无新版本、局部回滚新版本；交付时提供可打开的本地入口。"
  critical_value_source: "迁移、登记与修改入口实际返回的对象版本、change ID 和历史游标；后续命令使用捕获的实际值，示例中的版本数字仅说明契约。"
  must_cross: "原有文件校验 -> 真实迁移切换 -> 既有登记/凭据脚本与新修改入口 -> 备份 -> 同事务修订/指针提交 -> 新进程 history/diff/show -> 局部回滚提交 -> 再次新进程查询。"
  forbidden_bypasses: "不直接预填 revisions，不调用内部保存函数替代命令，不用旧文件读回证明库内状态，不伪造密码改动摘要，不把远端 mock 结果当本机提交证据。"
  fresh_state_probe: "每次保存/失败/回滚后用独立进程查询当前值和历史；检查同一失败操作无部分生效、重复保存无多余修订、版本冲突仅一方提交。另在真实空库用 create 登记 server、deploy_target 与 service，用 delete 验证引用拒绝、解除引用后删除、同名重建延续修订；真实迁移在提交点前后中断，各用新进程恢复并检查旧源清理可重入。"
  final_tree_evidence: "记录实际已安装包来源、绑定和 SQLCipher 版本、最终相关 Git tree/diff 摘要与产物摘要；入口、存储、迁移、差异或断言变化后重采。"
  negative_control: "先在未实现入口的树运行；另在 tests 边界令第二个对象写入抛错，并在隔离进程提交前终止，校验不能部分落库；不新增生产故障参数。"
  expected_fail: "旧树无法完成历史流程；若故意去掉回滚保护，完整性子断言必须捕获半更新；无写入不能满足正向版本和差异断言。"
- id: rv-2
  behavior: "在私钥缺失或不匹配、数据库不可用或取用记录无法保存时，尝试查询已迁移配置或运行需要凭据的命令"
  reviewer: verifier
  real_entry: "uv run zata-ops service show example-service; uv run python scripts/diagnostics/private_secrets.py run --env EXAMPLE_TOKEN -- python -c 'import os; assert os.environ.get(\"EXAMPLE_TOKEN\")'; uv run zata-ops vault access-log --name EXAMPLE_TOKEN; uv run zata-ops --help"
  expected: "操作失败并给出可处理的原因，不回退到旧文件，不回显凭据；凭据取用无法记录时不启动目标命令，已有配置与版本保持完整。"
  mock_boundary: "实际 SQLCipher、age、缺失或不匹配私钥、存储权限、子进程启动与原有脱敏执行器必须真实；不接真实运维服务。"
  tier: R3
  test_layer: e2e
  required_for_acceptance: true
  critical_value_source: "运行时合成的 age 身份与凭据；实际 CLI 脱敏 reason、确切修订和取用事件；复制子场景使用 secret list 实际返回的名称及当前版本；子进程在临时目录产生的无秘密启动标记。"
  must_cross: "实际安装与 CLI 加载 -> 活动模式解析 -> SQLCipher 驱动和真实解锁 -> 指定凭据选取 -> 事件提交 -> 真实子进程；失败分支必须停在交付前。"
  forbidden_bypasses: "不得用普通 SQLite、空密钥、跳过私钥解封、legacy 同名凭据、内部 run helper 或仅一个异常 mock 证明加密和关闭行为；不得在 argv/报告中放密码。"
  fresh_state_probe: "新的 SQLCipher 进程核对配置和修订未被失败操作改变；读取真实取用事件，并以启动标记区分拒绝交付与目标成功；普通 SQLite 无法读取 schema。另用真实系统剪贴板分别在 macOS 和 Linux 桌面环境验证：捕获 secret list 返回的名称，运行 secret copy，独立读回并在内存中核对合成值，仅输出比较结果；再用 access-log 核对对应版本及复制结果。负例用独立进程核对无终端、私钥缺失或不匹配、记录无法保存、无剪贴板会话时拒绝复制，审计失败与私钥失败时原剪贴板内容保持完整。"
  final_tree_evidence: "rv-2-security.txt 记录最终 tree/diff、库/驱动版本、各失败 reason 和不含秘密的断言摘要；密钥、日志、选择器或执行器变动后重采。"
  negative_control: "同一合成目录先用正确材料运行，必须产生真实子进程启动标记和取用记录，再换私钥缺失或不匹配/不可写目录；隔离的负例放入同名旧凭据，验证不能偷用；未实现树先红。"
  expected_fail: "仅拒绝所有操作的实现无法通过正向取用；若绕过事件写入或启用旧值回退，失败场景出现启动标记；若驱动未加密，普通 SQLite schema 读取成功即拒收。"
- id: rv-3
  behavior: "在有写入的情况下备份，再在只配置对应私钥的新目录恢复；另用损坏归档尝试恢复"
  reviewer: human
  real_entry: "uv run python scripts/diagnostics/private_config_backup.py --help; uv run python scripts/diagnostics/private_config_backup.py backup --private-dir synthetic-private; uv run python scripts/diagnostics/private_config_backup.py restore synthetic-backup.tar.gz.age --private-dir synthetic-restored; uv run python scripts/diagnostics/private_config_backup.py restore synthetic-backup.tar.gz.age --private-dir synthetic-restored --apply; uv run zata-ops vault history"
  expected: "恢复后的当前配置与历史属于同一快照，用对应私钥解锁后可用；损坏归档不会覆盖原有配置；明确显示备份的历史截止点。"
  mock_boundary: "使用临时 age 身份和合成库，不 mock SQLCipher、age、快照、并发写入、归档验证和恢复切换；每次在独立新目录中只配置双接收者中的一把测试私钥，分别恢复同一份归档。"
  tier: R3
  test_layer: e2e
  required_for_acceptance: true
  presentation: "tasks/evidence/P1-FEAT-20261126-180503-local-encrypted-config-history/rv-3-recovery.txt；纳入 human-review-checklist.md，展示实际归档路径、历史截止序号、恢复后的对应版本与损坏归档拒绝结果，全部为合成数据。"
  critical_value_source: "backup 实际返回的归档路径、归档内 manifest 截止序号与库 ID；并捕获真实 CLI 写入预览的 guard；用捕获路径原样恢复，合成文件名是示例，不能另造等价归档。"
  must_cross: "协调写入/快照锁 -> 加密目标快照 -> age 真实归档落盘 -> 新目录预览 -> 外层解密与内层解锁 -> 完整性/引用校验 -> 原子切换 -> 新 CLI 进程历史及凭据可用性检查。"
  forbidden_bypasses: "不得拷贝运行中主库、制作明文中间库、从源目录取未归档的解锁材料、在写入进程内直接断言恢复成功、重建等价归档或跳过现有目录保护；merge 不得逐对象拼库。"
  fresh_state_probe: "独立进程核对 manifest 截止点的当前配置/修订/事件；源目录在备份后继续写入，再证明恢复不含后写内容；损坏/错误钥匙/merge 后重查原库与附件。逐个文件替换边界及提交点前后强制终止应用进程，用独立 CLI 证明库与附件分别完整回到旧快照或切到新快照；另恢复旧快照并重新产生相同版本号，使用恢复前实际捕获的 guard 执行更新及回滚，均被拒绝，新预览则可应用。"
  final_tree_evidence: "rv-3-recovery.txt 记录原归档和恢复快照摘要、tree/diff、实际版本及合成截止点；备份/恢复/锁/schema 变化后重采，数据库密钥和私钥不入证据。"
  negative_control: "先成功恢复同一个真实归档，再复制并篡改归档、换错 age 身份、篡改内层数据库密钥包；同时保留可查询的目标基线，证明失败不覆盖断言有实际对象；未实现树先红。"
  expected_fail: "损坏或错密钥恢复若覆盖目标即失败；停写前后制造的修订可区分不一致文件复制；完全不执行恢复不能满足新目录的真实内容断言。"
```

场景工作目录为临时隔离仓库；`synthetic-patch.json`、清单及凭据由脚本先通过实际登记入口准备，`ZATA_OPS_PRIVATE_DIR` 指向合成目录。命令示例的版本／归档路径须替换成前一条真实返回值，由场景脚本捕获，不人工拼接。每个场景立即写独立证据，不等全部完成再汇总。故障优先检查活动存储选择、绑定是否为 SQLCipher、备份密钥来源、路径权限与事务边界；不得用未验证状态跳过验收。

相关回归命令（新增文件实现后运行）：

```bash
uv run --extra vault pytest tests/test_local_vault.py tests/test_private_secrets.py tests/test_private_services.py tests/test_private_backup_encryption.py -q
uv run zata-ops --help
uv run zata-ops vault --help
uv run mkdocs build --strict
```

还须按 §7.4 实际命中补跑应用检查、部署目标、数据库角色及远端模式的现有契约测试。无需真实生产凭据；不启动真实远端变更。文档与 raw 证据先检查秘密与真实标识，只有脱敏三份报告可进 Git。独立验收 verifier 在实现完成后审查完整证据链，不把本次 PRD 写作视为功能验证。

### 7.7 External Validation

以下来源于 2026-11-26 核验；是约束依据，不代表本机已安装或验证这些依赖。`sqlcipher` 当前未在 PATH，故 native 绑定安装与快照 API 是实施最先完成的技术验证，失败需更新本 PRD，不能改用明文后端交付。

| Topic | Source | Checked On | Relevant Finding | Impact On Recommendation |
| --- | --- | --- | --- | --- |
| 整库加密 | [SQLCipher Design](https://www.zetetic.net/sqlcipher/design/) | 2026-11-26 | SQLCipher 加密数据页和 journal 页，临时文件另需配置 | 启用内存临时存储，验证数据库及旁路文件不含合成明文。 |
| 解锁和加密导出 | [SQLCipher API](https://www.zetetic.net/sqlcipher/sqlcipher-api/) | 2026-11-26 | 设置 key 后要实际读取验证；支持带密钥 ATTACH 和 sqlcipher_export | 检查实际驱动和解锁；快照目标必须明确加密，不能假设复制自动安全。 |
| Python 绑定 | [sqlcipher3 项目](https://github.com/coleifer/sqlcipher3) | 2026-11-26 | Python DB-API 绑定依赖可用的 SQLCipher 构建 | 新增可选 extra，实机安装后再锁版本，不影响基础 CLI 导入。 |
| 公私钥恢复 | [age 官方手册](https://github.com/FiloSottile/age/blob/main/doc/age.1.ronn) | 2026-11-30 | 公钥加密，任一匹配接收者的私钥可解密 | 同一接收者集合覆盖外层归档和密钥包，私钥独立保管。 |
| 密钥分离 | [SQLCipher key material](https://www.zetetic.net/sqlcipher/database-key-material/) | 2026-11-26 | 应用负责密钥管理 | 数据库密钥随机生成，磁盘只保存其 age 密文。 |

### 7.8 Low-Fidelity Prototype

No interactive prototype file changes in this PRD. 无 Web 界面，不创建网页原型。终端行为目标由 §1 样例、§7.6 命令与 §9 主演示共同定义，终端证据必须来自实际入口。

## 8. Delivery Dependencies

### Delivery Dependencies

- Depends on tasks/issues:
  - none
- Gate type: none
- Sequence: via-main
- Notes: 已检查 pending 与 archive。远端 OpenBao PRD 共享部分 CLI，但不构成本机功能的交付前置；保持显式模式契约并运行回归。依赖安装验证属于本任务内工作。

## 9. Acceptance Checklist

### 9.1 人读呈递区（Human Review Surface）

**主演示脚本**：实现后录制一份独立终端演示，使用合成数据，字幕标清每步；真实依赖为本机 SQLCipher 与 age，不需远端服务，不拿回归测试录屏替代演示。

1. 展示初始化／迁移后的本机模式和配置摘要，明确没有后台服务。
2. 修改用户名与密码，查询历史与差异：用户名有前后值，密码只有版本；同值保存不增加版本。
3. 只恢复用户名，展示新增修订和未改变的密码版本；说明密码回滚的远端边界。
4. 产生加密备份，展示截止序号；在只配置对应私钥的新目录恢复并核对同一历史。
5. 尝试损坏归档恢复，展示拒绝结果以及原配置仍然可查。

本表是拟交付入口，当前均未生成；实施交付时逐项填入实测结果，不得把下面的命令描述成现在即可打开已有证据。

| 要观察的结果 | 交付时的 presentation 与可执行入口 | 十秒自查 |
| --- | --- | --- |
| 修改差异、密码遮蔽、同值无新版本及局部回滚（rv-1） | 合成终端原始产物 `tasks/evidence/P1-FEAT-20261126-180503-local-encrypted-config-history/rv-1-history.txt`；汇入同目录 `human-review-checklist.md`，交付时可用 `open tasks/evidence/P1-FEAT-20261126-180503-local-encrypted-config-history/human-review-checklist.md` | 在“用户名”差异处看前后值，在“凭据”处只看到版本；恢复记录是新增版本。 |
| 新目录恢复后的截止点与原配置保护（rv-3） | 合成终端产物 `tasks/evidence/P1-FEAT-20261126-180503-local-encrypted-config-history/rv-3-recovery.txt`；汇入上述同一份 checklist 并使用同一 open 入口 | 对照备份与恢复的截止序号，损坏归档后目标版本未变化。 |

rv-2 的加密、拒绝交付、失败关闭和秘密扫描由执行器与 verifier 检查，机器证明在 §9.2，成功日志不作为单独人审页面。主演示在 checklist 首屏给可执行打开命令；若采用 HTML companion，必须按 skill 模板生成、与 Markdown 内容一致，并在真实浏览器验证首卡可见与零 pageerror 后呈递。当前文档阶段不生成虚假证据。

### 9.2 Acceptance Evidence Package

证据顺序：§2 决策对应的 R3 实测和负例 → 既有消费者及远端 R2 契约 → R1 帮助／文档。目录为 `tasks/evidence/P1-FEAT-20261126-180503-local-encrypted-config-history/`；只有同 stem 的 `.verification-plan.md`、`.evidence-report.md`、`.verifier-report.md` 三份脱敏报告进 Git，原始日志、录屏和验证脚本不进代码 diff。evidence-report 以 `## 人审导航 / Human Review Navigation` 开头，重现 §9.1 的入口与实测关键结果；记录真实已安装源码来源、版本、最终相关 tree/diff 及产物摘要。任何相关实现变化使受影响证据过期。

### Architecture Acceptance

- [x] `vault` 存储、用例、解锁、CLI 和活动源解析边界符合 §5／§7.1，没有引入新服务或另一套业务模型；证据为依赖与入口差异审阅记录。
- [x] §7.4 每个活动读写消费者都完成分类与切换，旧文件仅用于未迁移或明确导入路径；证据为搜索清单和真实消费者回归摘要。

### Dependency Acceptance

- [x] macOS／Linux 干净环境安装 vault extra，真实 `cipher_version`、错误数据库密钥与普通 SQLite 拒读均通过；缺少 extra 时基础 CLI help 可加载。证据为 rv-2-security.txt 与安装矩阵。
- [x] 真实 age 私钥解封、缺失或不匹配私钥拒绝、仅凭匹配私钥的新目录恢复均验证。证据为 rv-2-security.txt、rv-3-recovery.txt 和平台 smoke 摘要。


### Behavior Acceptance

- [x] 配置与密码同次保存、同值无新修订、普通字段差异、秘密遮蔽、引用删除保护、局部回滚、事务中断与双进程冲突符合 §7.1；证据为 rv-1-history.txt 及新增存储测试。rv-1 另记录真实空库登记、引用删除拒绝和同名重建。
- [x] 迁移备份成功后才切换，基线来源明确，失败不部分激活、重试不重复导入；切换后旧源清理完成或明确阻塞，不能误报成功。证据为 rv-1-history.txt 和迁移中断子场景。
- [x] 凭据交付前事件持久化，失败无子进程启动，结尾事件失败不自动重试；普通输出和事件无当前／历史秘密。证据为 rv-2-security.txt 与敏感输出扫描摘要。凭据列表、just 名称兼容、私钥解锁和交互确认、真实剪贴板复制、失败拒绝及复制审计均有子场景证据。
- [x] 备份快照一致、无明文中间库；新目录恢复、错误身份、损坏、较新 schema、已有目标保护和库组 merge 均符合 §7.1。证据为 rv-3-recovery.txt 与实际归档摘要，包含切换中断后的库与附件一致性，以及相同版本号下恢复前 guard 被拒绝、新 guard 成功的结果。
- [x] 数据库账号命令保留远端补偿和状态不确定报告，本机回滚不被描述为远端密码已恢复；证据为现有角色命令契约回归和 rv-1 的边界输出。

### Documentation Acceptance

- [x] 新指南、现有私有配置／凭据／安装指南及 Agent 操作指引说明活动源、初始化、私钥保管、历史保留、备份恢复和三种模式；导航已注册。证据为文档 diff 与 `uv run mkdocs build --strict` 输出。
- [x] 公开 diff、三份报告和 Git 状态不含真实标识、凭据、私有库、临时导出；skill 权威源及安装副本同步规则得到遵守。证据为隐私检查与状态摘要。

### Validation Acceptance

- [x] rv-1／rv-2／rv-3 均通过实际 CLI、真实 SQLCipher、实际 age 和新进程查询，保留可判失败的负例与最终 tree/diff 关联；证据为三份场景产物及 verification-plan。
- [x] 安装后的真实入口和仓库脚本读取相同活动库，现有服务／应用／部署／数据库与远端模式契约回归通过；证据为相关 targeted tests 和 CLI 捕获摘要。
- [x] 独立 verifier 对最终证据链给出 PASS，未将工具／环境故障当作产品通过；证据为同 stem 的 verifier-report。最终工作区独立机器验收已达到 PASS。

### Delivery Readiness

- [x] 最终实现和证据已回写 §13 Final Reconciliation，无目标方案必需工作被移到后续阶段；证据为该记录与完整 FR 对照。
- [x] 实现交付的完成消息包含 §9.1 的实际入口与结果；若后来授权 PR 则按 PRD skill 发布同一人审表，不发布私有材料。证据为交付文本或已授权 PR 的证据呈递。

### Human-Confirmed (来自 Part A 风险地图)

- [x] 接受 §2 第一个决定的实际结果：配置范围、加密历史、迁移清理和本机回滚边界符合预期；依据 rv-1／rv-3 对应的呈递材料。
- [x] 接受 §2 第二个决定的实际结果：解锁、独立恢复材料、平台范围和本机审计边界符合预期；依据 rv-2 证明摘要及恢复呈递材料。
- [x] 已查看 §9.1 主演示及两项呈递结果，历史与恢复的实际终端体验符合需求；此项仅记录实现后的人工验收。

验收记录（2026-12-01）：用户查看人审材料后在对话中明确回复「同意， 我确认ok」，确认上述三项符合预期。

## 10. Functional Requirements

- **FR-1**：提供无需网络与常驻服务的本机加密库；真实配置、凭据、修订及事件存于 SQLCipher，数据库、标记、锁及备份均为私有文件。
- **FR-2**：支持新建和显式迁移服务器／嵌套应用、服务、部署目标及凭据；迁移前备份与验证，切换可重入，已有备份不伪造历史，其他私有附件不自动迁入。
- **FR-3**：每次成功修改以一个事务写入当前指针、完整修订和变更记录；支持配置对象的新建与删除，跨对象引用有效，相同内容无新修订，过期 guard 被拒绝，冲突或中断不产生部分更新。
- **FR-4**：按对象及序号分页查询历史，普通字段支持准确前后差异；保留操作来源、系统用户、UTC 时间与全局序号，不把自报标签当认证。
- **FR-5**：保留加密的密码旧版本；历史、差异、异常和事件不输出秘密正文或秘密指纹，默认不自动删历史。
- **FR-6**：记录经工具交付的确切凭据修订和关联操作；记录成功后才交付，任一凭据／记录失败不启动命令，保留已有执行脱敏和退出码语义。支持凭据元数据列表和经私钥解锁及交互确认的当前值剪贴板复制；复制前持久化事件，复制结果可审计。
- **FR-7**：回滚默认预览，应用核对预期版本并新增修订；支持普通字段局部恢复，秘密恢复需明确确认并说明不改变远端状态。
- **FR-8**：通过真实加密快照进行一致性备份，归档含校验与截止点，复用 age、权限、恢复前备份、轮换和手动复制提醒；禁止明文中间库。
- **FR-9**：恢复默认预览，在暂存区完整验证后应用；换机仅凭对应私钥与归档可恢复，损坏不覆盖，切换中断可重入，实际恢复使原写入预览失效；库组合并及 legacy 归档边界符合 §7.1。
- **FR-10**：现有服务、清单、应用、部署、数据库及凭据脚本使用同一活动源；迁移后解锁／库故障不隐式退回文件，显式远端契约保持。
- **FR-11**：新增库的安装、解锁、状态和错误对 CLI 用户明确可见；使用现有 age 私钥解封数据库密钥，基础 CLI 不强制依赖 native extra，Windows 按 §7.1 保持既有入口并明确拒绝加密库操作。
- **FR-12**：文档和产品输出准确描述历史起点、保留、快照截止点、私钥与备份独立保管、平台范围，以及本机身份和审计无法防绕过的边界。

## 11. Non-Goals

- 新建或部署 OpenBao、HTTP API、Web UI、守护进程、跨机同步、多用户角色／MFA／不可篡改日志服务。
- 审计本机管理员的任意文件读取、区分同一系统身份下的人和 Agent、证明人眼实际查看、追踪凭据离开工具后的使用。
- 自动更改远端密码、自动验证旧密码仍可登录、跨远端系统与本机库的分布式事务。
- 迁移 SSH 私钥、应用运行时 dotenv、证书或所有 `config/private/` 文件；把完整私有目录描述成已加密。
- 通用明文秘密导出、密码显示命令、任意 rename、历史垃圾回收、数据库密钥及接收者轮换或首版 Windows 本机库支持。
- 自动 `git add`、commit、push、创建 PR 或部署；这些不属于本次 PRD 写作授权。

## 12. Risks And Follow-Ups

- 所有匹配私钥都丢失时无法恢复；初始化／迁移的恢复预演是交付必需项，不能以风险提示替代验证。
- 同系统身份可读取并使用私钥时，Agent 也可解锁；本机记录可能被删除或回滚，因此产品描述只承诺工具内追溯。
- SQLCipher native 绑定增加安装成本；第一项实施工作验证 macOS／Linux 构建、Python 版本和加密快照，实际锁定结果回写依赖与本 PRD，不降低加密要求。
- 保留全部历史会增加磁盘和敏感旧值暴露面；本次默认完整保留并显示库／备份体积，未来的明确清理策略需单独设计，不能本次暗中清除历史。
- 手工编辑或其他程序已复制的旧秘密不可能随本次迁移收回；只清理明确四类源，历史备份按现有策略保管，不宣称安全擦除。
- 恢复只能回到备份截止点；恢复前自动备份、截止点展示和重新查询必须实现，库外远端账号是否仍匹配由实际服务流程负责。

## 13. Decision Log

| ID | Decision | Chosen | Rejected | Rationale |
| --- | --- | --- | --- | --- |
| D-01 | 部署形态 | 仓库内离线 CLI 与本机库 | 本机／远端新增 OpenBao 服务 | 用户明确希望省去服务部署。 |
| D-02 | 加密范围 | SQLCipher 整库加密，含当前配置与历史 | 普通 SQLite 仅加密密码列；明文文件旁加日志 | 账号、端点、备注和旧版本同样需要静态加密。 |
| D-03 | 活动数据源 | 已迁移目录仅使用配置库 | 数据库与 TOML／dotenv 双写 | 只有一个权威源才能避免历史与实际使用脱节。 |
| D-04 | 历史与回滚 | 完整修订，回滚新增版本，秘密默认不回显 | 覆盖旧修订或只恢复整份旧备份 | 用户需要查看逐次修改及恢复单个普通字段。 |
| D-05 | 密钥来源 | 独立随机数据库密钥，现有 age 公钥包裹、对应私钥解封 | 单独设置配置库口令或保存明文数据库密钥 | 兼顾离线操作和换机恢复，同时避免随数据复制密钥。 |
| D-06 | 本机审计 | 工具交付前持久化，系统身份与自报来源分开 | 把进程标签当强身份或宣称防管理员篡改 | 同一系统用户的进程不能提供独立的身份边界。 |
| D-07 | 备份机制 | 加密一致性快照后接 age | 直接打包活动主库或明文中间库 | 当前逐文件归档不能单独证明数据库时点一致。 |
| D-08 | 交付范围 | 存储、历史、消费者和恢复共同交付 | 新库先上线，迁移／恢复留到后续阶段 | 拆开会让旧源清理后出现不可恢复或无历史的窗口。 |

### Final Reconciliation

- Interpretation: implementation verified — 用户已同意对话中的本机方案，§9 的实际结果由用户确认。
- Public behavior and contracts: implemented and machine-verified — 初始化、迁移、guard 写入与回滚、查询和复制、加密快照恢复及现有诊断入口已验证。真实私有目录未迁移。
- Related PRD status: confirmed — OpenBao 为独立远端路径，无硬依赖；实际隔离测试通过。
- Requirements and risks: verified — macOS 196 项回归、独立启用的 2 项 OpenBao 测试、Linux 65 项定向回归、20 个恢复中断场景和真实 PostgreSQL 补偿均通过。独立 verifier 核对最终工作区和 11 份原始证据指纹并给出 PASS。Windows 实机验收已按用户决定移除。
- Acceptance record: 用户已在对话中确认 §9 Human-Confirmed 的三项结果。机器验收保持 PASS，证据目录继续保留。
- Reconciled differences:
  - 当前源码以 CLI 为实际入口，无新增常驻服务。
  - 本机回滚恢复历史配置值，远端密码状态由远端轮换流程负责。
  - 同一备份的两把测试私钥均已独立恢复，生成后的写入留在较新的活动库。

## Change Log

### 2026-11-26 · 建立本机加密配置与历史 PRD

- Type: scope
- Before: 现有本机文件保存当前配置，加密备份可恢复整份快照，没有逐对象修订查询。
- After: 定义无额外服务的 SQLCipher 配置库、原子修订、取用记录、迁移与加密备份恢复目标。
- Reason: 用户需要查看每次配置和密码修改，并希望只拉仓库即可在安装初始化后使用。
- Impact: 仅新增待办 PRD；不修改代码、不迁移真实配置、不读取凭据、不改变其他待办状态。
- Review: 已完成仓库与上游资料核对；结构检查、YAML 解析、行为样例与判据对应、功能摘要覆盖及私有路径／IP 扫描通过；`uv run mkdocs build --strict` 通过。完成态检查器仅报告 16 项实施验收未勾，符合 pending 状态；实现及产品验收尚未开始。

### 2026-11-30 · 补齐切换、写入预览与平台契约

- Type: scope
- Before: 切换缺少可恢复的提交协议；写入按显示版本校验；迁移后部分对象缺少新增与删除入口；Windows 只列为首版范围外。
- After: 定义持锁提交与重入、绑定激活 ID 和修订的写入 guard、新增与删除契约，以及 Windows 文件模式兼容和加密库拒绝行为。
- Reason: 避免中断造成混合状态、恢复后旧预览误提交、迁移后清单无法维护，以及跨平台误用。
- Impact: 更新 rv-1、rv-3 和 Windows 兼容验收，产品实现待开工。


### 2026-11-30 · 统一凭据列表与复制入口

- Type: scope
- Before: 凭据列表使用 just 入口，手动使用没有剪贴板命令。
- After: 统一为 `zata-ops secret list` 和 `zata-ops secret copy NAME`，保留 just 名称列表，补充复制前重新验证主密码、取用审计和实机验收。
- Impact: 产品实现与剪贴板实测待开展。


### 2026-11-30 · 复用备份私钥解锁配置库

- Type: scope
- Before: 单独配置库口令与 age 备份私钥共同用于恢复。
- After: 独立随机数据库密钥由现有 age 公钥包裹，使用对应私钥解锁和恢复。复制仍需交互确认和审计。
- Reason: 复用现有备份身份，减少换机恢复时需要独立保存的材料。
- Impact: 更新解锁、迁移、备份、恢复、剪贴板和验收契约。此前用合成口令完成的 SQLCipher 加密导出验证仅证明导出能力，已在 macOS 用临时 SSH ED25519 身份验证真实 age 封装与解封、错误身份拒绝、SQLCipher 32 字节 raw key 重开及普通 SQLite 拒读。实际 CLI 及整份归档恢复仍待实施验证。


### 2026-11-30 · 本机存储与列表入口的实施进度

- Type: execution
- After: 增加 SQLCipher 可选依赖、age 数据库密钥包、加密快照导出、原子修订写入和文件模式下的 `zata-ops secret list`。`just secret-list` 委托给名称列表兼容入口。
- Review: macOS 上通过 37 项定向测试。真实 age 双接收者测试验证两把临时私钥分别能打开加密快照，另有错误私钥、普通 SQLite 拒读、事务回滚和同值保存回归。已安装 CLI 在隔离检出中验证元数据输出、兼容输出及库标记拒绝回退。
- Impact: 活动库的初始化、迁移、恢复、消费者接入、历史 CLI、凭据取用审计和剪贴板复制仍待完成。上述底层测试不作为 rv-1／rv-2／rv-3 的最终证据。

### 2026-11-30 · 加密库查询与复制入口的实施进度

- Type: execution
- After: 接入加密库标记、互斥打开与解锁失败保护，新增状态、历史元数据和取用日志入口。凭据列表读取加密库版本和关联服务。复制命令要求交互确认，写入剪贴板前提交审计。
- Review: 用独立 CLI 进程读取合成加密库，核对列表、历史和取用事件只包含元数据；检查无交互终端时拒绝复制，以及密钥包缺失时不读取明文文件。
- Impact: 真实系统剪贴板、活动消费者切换、初始化、迁移、备份恢复及写命令仍需验收。


### 2026-11-30 · 完成本机主流程并登记平台验收缺口

- Type: execution
- After: 实现初始化与恢复预演、文件迁移、带 guard 的配置写入与回滚、审计交付、加密快照与双私钥恢复。服务登记、部署目标、数据库角色和配置查询接入活动源。
- Review: macOS 本地测试、Python 3.11 加密库专项与严格文档构建通过。Linux ARM64 核心场景及独立 X11 交互复制通过。真实配置和密钥均未修改。
- Impact: PRD 保留在待办。Windows 实机、macOS 隔离剪贴板、独立验收及人审呈递保持开放。


### 2026-12-01 · 补测中断恢复及原生剪贴板

- Review: 补测迁移提交前后中断、重试不重复迁入、双进程 guard 冲突、引用保护、较新 schema 拒绝、库组合并和 macOS 隔离 AppKit 剪贴板。实际 CLI 演示记录两把临时私钥分别恢复同一份归档，以及损坏时原库保持可查。
- Impact: 人审入口为 §9.1 的本机 checklist 与终端实录。Windows 实机、默认 macOS 剪贴板和独立验收仍保持开放。


### 2026-12-01 · 移除 Windows 实机验收

- Scope: 按用户决定移除 Windows 实机验收与对应的交付门槛。Windows 继续遵循 §7.1 平台行为约定。


### 2026-12-01 · 验证 macOS 系统剪贴板

- Review: 使用真实系统 `pbcopy` 和 `pbpaste` 通过专用 font 剪贴板独立核对复制值、版本与审计结果。前置审计失败时保留该剪贴板的原测试值。日常剪贴板未参与。


### 2026-12-01 · 修复独立验收发现的问题

- Review: 加固迁移与旧模式读写的协调锁、恢复路径隐私保护、age 错误脱敏、活动 doctor、写入预览和交互式凭据写入的版本校验。独立复核未发现上述实现问题仍存在。宏观结论为 INCONCLUSIVE，待完整验证矩阵确认。
- Evidence: 修复后重新录制三组场景，macOS 全套回归 193 项通过、2 项跳过，严格文档构建通过。


### 2026-12-01 · 完成机器验收

- Review: 补齐 20 个恢复故障边界、最终平台回归、真实 PostgreSQL 补偿、空库登记、交互式服务登记、恢复后 guard、剪贴板和加密包负例。修复 PostgreSQL 错误输出及服务器 IP 从 JSON 持久化后的类型校验。
- Result: 最终机器验收独立复核为 PASS。PRD 保留在待办，等待用户确认 §9 Human-Confirmed。


### 2026-12-01 · 用户确认验收并归档

- Acceptance: 用户确认配置历史与回滚、双私钥恢复和凭据审计，五步终端演示符合预期。
- Result: 机器验收和人工确认均完成，PRD 移入归档。
