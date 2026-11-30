# PRD: 多应用统一身份边界与平台管理员 Realm 隔离

> ✅ **交付前置**：无外部任务前置；跨仓库交付顺序见 §8，那里是唯一事实源。

> 🧍 **验收状态**：本地验收通过，待人审。本行是 §9 Acceptance Checklist 的投影，那里是唯一事实源。

Part A 用于确认目标与边界，Part B 用于实施。本文件是跨仓库协调 PRD，保存在 zata-ops。实施包含本地合成环境的迁移与恢复演练。正式环境切换须独立授权。

## Feature Overview (功能一览)

本节投影 §10，不独立定义行为。

- 普通用户与组织管理员共享业务身份，平台管理员使用独立身份域（FR-1、FR-2）。
- 新应用复用统一接入契约，各应用单独授权管理员（FR-3）。
- FreshAI 完成管理员绑定和会话迁移，保留现有组织角色边界（FR-4、FR-5）。
- 本地与部署环境具备可复现的配置、迁移、回退和验收流程（FR-6）。

# Part A · 人审层 (Review Layer)

## 1. Introduction & Goals

### Problem Statement

现有接入文档将 FreshAI 用户 Client 和管理 Client 放在业务 realm 中，部署模板只导入业务 realm。独立 Client 尚未形成独立的管理员身份与登录会话边界。现有管理员首次登录依赖已验证邮箱绑定，切换身份域需要处理已有绑定和登录态。

### Interpretation (解读回显)

为所有接入应用建立同一身份边界：普通用户与组织管理员共享业务身份；平台管理员使用单独账号、独立登录会话和更强认证。FreshAI 是首个落地应用。以下样例原文进入 §7.6，修改样例即修改验收目标。

| 验证方式 | 输入／动作 | 预期结果 |
|---|---|---|
| 👀 人审 + 自动验证 | 用户已登录业务端，随后打开平台管理端 | 仍须完成独立管理员登录与多因素认证；业务账号不能进入平台后台 |
| 🤖 自动验证 | 同一业务用户管理 A 组织，同时作为 B 组织普通成员访问管理操作 | 只能执行 A 组织被授权的操作，B 组织管理操作被拒绝；不获得平台权限 |
| 🤖 自动验证 | 仅获 FreshAI 授权的平台管理员尝试进入另一应用，或迁移后重用旧管理会话 | 另一应用拒绝未授权管理员；旧会话与旧身份绑定均不能继续访问管理接口 |

我默默定了这些：

- 本次硬隔离指身份、认证流程、会话与信任边界隔离；推荐同一身份服务实例中的两个 realm，不承诺进程、数据库或主机级隔离。
- 各环境分别配置业务与平台管理身份域；不混用测试与生产账号。
- 各应用维护自己的组织成员关系和平台授权，不新增统一组织服务。
- 组织管理沿用现有权限；组织管理员身份不自动授予读取成员对话正文的能力。

我理解为不做：

- 不新建 zata-ops 网页控制台，不重做 FreshAI 组织产品。
- 不拆出第三套组织管理前端，不在本次安全隔离中重构业务端页面布局或新建跨前端共享 UI 包。
- 不建设统一组织／计费／权限服务，不批量改造尚未指定的其他应用。
- 不默认采购或部署独立身份服务实例。

可证伪解读：业务身份不能通过邮箱相同、角色同名、复用登录态或另一登录入口取得平台权限；平台身份也不能自动获得所有应用的管理权。

- [ ] 用户确认上述解读与行为样例（用户填写）。

### What The User Gets

一套可供新应用复用的身份边界规范，以及完成该规范接入的 FreshAI；组织管理员仍使用原业务账号。

### Measurable Objectives

所有三组行为样例通过真实入口验证；跨身份域、跨组织和跨应用的越权全部被拒绝；迁移后旧管理员会话失效，业务用户身份与组织关系保持完整。

## 2. Human Review Map

### 身份隔离到什么程度？

推荐在同一身份服务实例中建立独立平台管理身份域，平台账号内部创建，要求多因素认证，业务用户无法自动变成平台管理员。该方案隔离身份与会话，但共享实例的运维权限和故障影响仍然存在。平台管理身份域的登录入口面向管理端用户开放，默认依靠强密码、强制多因素认证与防暴力破解保护（必要时可在反向代理按来源做额外限制）；身份系统运维后台仍不对外公开，各环境分别维护独立的业务与管理身份域。

请确认：是否采用上述 realm 级硬隔离？验收：业务端已登录时，平台端仍要求独立管理员认证，错误身份被拒绝。

- [ ] 采用独立 realm（推荐）。
- [ ] 改为独立身份服务实例，实施前修订部署与成本方案。

> 注：用户已在 2026-11-30 对话中确认采用推荐方案（独立 realm）；按流程规范保留勾选框由用户按需自填。

### 是否按显式授权迁移平台管理员？

推荐保留各应用独立授权；管理员迁移使用经审核的一对一身份映射，不凭同邮箱自动关联；切换时撤销旧管理会话。组织角色和普通用户账号保持原样。风险是映射遗漏可能导致管理员无法登录，需要演练恢复路径。

请确认：是否采用显式绑定迁移，并禁止跨应用自动授权？验收：迁移后新身份可访问已授权应用，旧会话、业务身份及未授权应用访问均失败，组织权限回归通过。

- [ ] 确认上述迁移和授权边界。

> 注：用户已在 2026-11-30 对话中确认采用推荐方案；按流程规范保留勾选框由用户按需自填。

自动门禁，不需要逐项人工审阅：配置一致性、回调校验、组织权限回归、迁移完整性、文档与备份恢复检查。

本次明确不涉及：新建组织权限产品、拆出第三套前端或跨前端共享 UI 重构、跨应用组织同步、平台自定义角色编辑器。默认复用现有持久化字段，不预设新增数据库表。

## 3. Usage And Impact After Implementation

- 普通用户：继续从业务端登录，原账号、组织关系和个人数据保留。
- 组织所有者／管理员：仍在业务端切换组织并管理被授权资源，不进入平台后台。
- 平台管理员：使用单独平台身份完成多因素认证；只能进入已获本地授权的应用。已有管理员需迁移后重新登录。
- 运维人员：通过既有身份中心运维入口配置两个身份域、登记应用、执行备份及受控迁移；身份中心自身的运维账号不作为业务平台账号使用。
- 开发者及 API 调用方：依照统一契约区分两类身份与会话；现有业务 API 使用方式保持不变，旧平台登录态不继续兼容。

## 4. Requirement Shape

- Actor：普通用户、组织所有者／管理员、平台管理员、运维人员、应用开发者及 API 调用方。
- Trigger：登录业务端或平台端、操作组织资源、新应用接入、管理员迁移。
- Expected behavior：身份域隔离、应用内授权、组织内角色判断、旧权限及时失效。
- Explicit scope boundary：zata-ops 统一基础设施及契约，FreshAI 首个接入；不建设跨应用组织服务。

# Part B · 执行器层 (Build Layer)

## 5. Repository Context And Architecture Fit

核验日期：2026-11-30，仅核对本地仓库，未核验线上状态。

| 仓库 | 已核实依据 | 影响 |
|---|---|---|
| zata-ops | `deploy/keycloak/compose.yaml`、`compose.dokploy.yaml`、`realm/realm.json` | 现有业务 realm 导入和代理白名单需要扩展 |
| zata-ops | `scripts/keycloak/local_setup.sh`、`local/docker-compose.testing.yml` | 复用本地实例和测试邮件基础设施，加入独立管理 realm |
| zata-ops | `docs/guides/keycloak.md` 的“应用管理端接入” | 已有 ADMIN_OIDC 配置契约；文档说明绑定不可直接更换 |
| FreshAI | `src/backend/core/use_cases/authenticate_admin_oidc.py`、`infrastructure/persistence/admin_repository.py` | 已有 issuer/subject 绑定和首次邮箱关联路径 |
| FreshAI | `src/backend/infrastructure/identity/keycloak_oidc_client.py` | 复用 OIDC 协议验证，不另造协议客户端 |
| FreshAI | `src/backend/infrastructure/persistence/models/organization.py` | 已有组织和成员持久化模型 |
| FreshAI | `frontend-admin/src/routes/(auth)/sign-in.tsx`、`frontend-public/package.json` | 两套前端；管理登录及业务组织流程均需真实入口验证 |

后端遵循 api → core → engines → infrastructure；迁移业务规则放既有 core 边界，持久化适配留在 infrastructure。zata-ops 不增加运行中的统一授权服务。

### Existing PRD Relationship

zata-ops pending/archive 未检索到同题身份隔离 PRD。FreshAI 相关条目：

- pending `P1-FEAT-20261112-030204-organization-permissions-keycloak.md`：存量企业组审计方案，已注明被自助组织方案更新；不依赖其旧授权设计，不恢复旧组织审计入口。
- archive `P1-FEAT-20261126-140231-self-service-organization-ownership.md`：组织角色和平台审计边界的现有依据，复用并回归。
- archive `P1-SEC-20261109-114610-freshai-keycloak-admin-sso.md`、`P1-FEAT-20261109-163010-freshai-keycloak-user-sso.md`、`P1-FEAT-20260625-183009-auth-portal-physical-separation.md`：现有双入口与 OIDC 接入背景。
- pending `P1-FEAT-20261112-163110-enterprise-mcp-governance.md`：相关组织治理工作，不作为本 PRD 前置，不扩大其范围。

本 PRD 是同一信任边界的跨仓库交付，维持单一协调与验收源；不另外复制两份相互漂移的需求正文。

## 6. Recommendation

Recommended Approach：扩展现有 Keycloak 部署为每环境双 realm，分别登记 `<app>` 与 `<app>-admin` Client。平台管理 realm 不设业务身份代理、不开放自助注册，使用经过版本核验的密码加 TOTP 流程。各应用独立授予平台访问权限。

### Proposed Solution Summary (实现机制)

运维显式供应业务与管理 issuer、Client 配置及管理员映射。代理层精确放行业务 realm 与管理 realm（含可选测试管理 realm `KC_TEST_ADMIN_REALM`，沿用防空回退规则；必要时可叠加来源限制），`master` 与 `/admin/` 仍不经公网代理。FreshAI 消费独立 ADMIN_OIDC 和 USER_OIDC 配置；严格校验 issuer、audience、签名、state、nonce、PKCE，并隔离本地会话 Cookie（独立 Cookie Name / Domain / Path，避免同根域串用或覆盖）。管理端退出登录时须同步清理管理 realm 的 OIDC SSO 会话（调用 `end_session_endpoint` 或等效注销），防止同浏览器退出后再次进入管理端时静默跳过密码与 MFA。禁止将 realm 登录成功等同于应用管理员授权。生产管理登录不能通过本地密码、验证码或旧回调绕过多因素认证；若现有应急入口存在，须禁用在线绕过路径并提供独立受控恢复流程。

保留 `(iss, sub)` 身份键；对平台管理员取消登录时按邮箱自动建立授权绑定，改由内部预绑定／迁移操作完成。旧业务身份及组织关系不迁移。既有管理员授权记录复用，不默认新增表。前端维持 `frontend-public`（普通用户与组织管理员）和 `frontend-admin`（平台管理员）两套入口，不拆出第三套前端，也不在本 PRD 内抽跨端共享 UI 包。

Alternatives Considered：仅分 Client 无法达到本次会话边界；独立实例提供更强运行隔离但增加备份升级成本；中央授权服务会扩大存储与跨应用耦合，当前不采用。

## 7. Implementation Guide

This section is a living implementation guide based on current repository analysis. If implementation discovers additional affected files, hidden dependencies, edge cases, or a better path, update this PRD before proceeding.

### 7.1 Core Logic

1. 核验实际 Keycloak 镜像版本、部署入口、当前管理员绑定与会话存储，只记录脱敏统计；真实值见私有清单。
2. 先备份，再配置管理 realm、管理员身份和各应用独立 Client。管理 realm 使用独立认证流；禁止复制业务自动建号设置。若管理 realm 导入模板使用 `${KC_ADMIN_REALM}`、`${KC_ADMIN_REALM_DISPLAY_NAME}` 等环境变量占位符，须同步加入 `KC_SPI_ADMIN__ALLOWED_SYSTEM_VARIABLES`；对于已运行过旧实例且数据库已存在其他 realm 的环境，`--import-realm` 仅在目标新 realm 尚不存在时执行首次导入，已有 realm 仍通过 `kcadm.sh` 受控更新。
3. FreshAI 启动配置拒绝业务和管理 issuer 相同的隔离部署；回调和会话消费均校验入口类型，隔离业务与管理会话 Cookie 作用域，并确保管理端退出清理管理 realm SSO 会话以免同浏览器静默跳过 MFA。对所有管理入口排查替代认证绕过。
4. 迁移命令默认 dry-run，显式映射旧绑定到新 issuer/subject；校验唯一性、账号 active 状态和目标身份存在；事务执行、重复执行幂等，冲突时拒绝整批操作。
5. 切换前验证新管理员可以完成认证；切换时更新配置与绑定并撤销全部旧管理会话。验证失败进入维护／恢复流程，不自动重新信任旧业务 realm。
6. 回退恢复配置及绑定快照，明确回退会恢复旧信任边界，须作为受控运维动作；已撤销会话不可复活，管理员重新登录。演练后才允许正式切换。

### 7.2 Change Impact Tree

```text
zata-ops
├── deploy/keycloak/{compose.yaml,compose.dokploy.yaml,.env.example}
│   └── 独立管理 realm 配置、导入、KC_SPI_ADMIN__ALLOWED_SYSTEM_VARIABLES 扩展与精确代理白名单（含 KC_ADMIN_REALM / KC_TEST_ADMIN_REALM 防空回退）；master 与管理控制台仍不公开
├── deploy/keycloak/realm/ [新增管理 realm 模板与通用 client 示例]
├── scripts/keycloak/ + local/docker-compose.testing.yml [双 realm 初始化、变量注入与恢复]
└── docs/guides/keycloak.md + deploy/keycloak/README.md + mkdocs.yml
    └── 通用接入契约、迁移手册、应用验收清单及 Client JSON 模板保存口径对齐；新文档才新增导航
FreshAI（路径均相对该仓库）
├── src/backend/core/use_cases/authenticate_admin_oidc.py [预绑定和拒绝自动关联]
├── src/backend/infrastructure/{identity,persistence} [既有协议、绑定、Cookie 作用域与会话/注销适配]
├── src/backend/api/ + 启动配置装配 [追踪实际管理依赖、issuer 校验与 OIDC 注销端点]
├── frontend-admin 登录入口 [接入独立认证、退出清理管理 realm SSO；禁止备用登录绕过]
├── frontend-public [组织角色和登录回归，默认无视觉变更；不拆第三套前端]
├── tests/api/test_auth_keycloak_oidc.py + tests/api/test_auth_user_keycloak_oidc.py
└── docs/ + mkdocs.yml [登录、迁移和组织／平台权限说明]
```

上述为起点，不是穷尽清单。Frontend impact：管理端登录跳转到独立认证流程；不设计新布局，不拆出第三套组织管理前端，不在本 PRD 内重构 `frontend-public` 组织布局或新增跨前端共享 UI 包，业务端无预期视觉改动。Prototype-image waiver：应用现有登录页保留布局，身份中心使用原生登录与 MFA 页面；不制作仿制身份中心原型，交付时呈递实际配置版本下的真实登录和 MFA 截图。

### 7.3 Risk Classification Register

| Change point | tier | decisive dimension/override | intervention | oracle/gate |
|---|---|---|---|---|
| realm 与认证入口隔离 | R3 | 身份信任边界 | §2 决策及真实反例 | RV-1 |
| 组织权限保持 | R2 | 跨租户授权 | 自动回归，不重定义已有政策 | RV-2 |
| 显式绑定迁移、跨应用授权和会话撤销 | R3 | 持久化安全状态、恢复风险 | §2 决策与迁移演练 | RV-3 |
| 接入文档与配置示例 | R1 | 可复用配置一致性 | 文档构建与示例初始化 | G-1 |

### 7.4 Architecture Diagram

```mermaid
flowchart LR
 U[普通用户与组织管理员] --> B[业务 realm]
 B --> BC[每应用业务 Client]
 BC --> O[应用内组织成员与角色]
 P[内部平台管理员] --> A[平台管理 realm / MFA]
 A --> AC[每应用管理 Client]
 AC --> L[应用本地管理员授权]
 K[身份系统运维] --> M[master realm]
```

默认不改表结构；管理员绑定字段的值改变，组织关系不变。若现有会话撤销机制不足，需要 schema 变更时先补充 ER 图、迁移及对应审批范围，不临时扩表。

### 7.5 Executor Drift Guard

在各仓库根执行适用搜索：

```sh
rg -n 'KC_REALM|KC_TEST_REALM|KC_ADMIN_REALM|ALLOWED_SYSTEM_VARIABLES|PathPrefix|realms/' deploy/keycloak scripts/keycloak local
rg -n 'ADMIN_OIDC|USER_OIDC|first_linked|oidc_issuer' src/backend tests
rg -n 'admin.*session|session.*admin|password|oidc|logout|end_session|cookie' src/backend/api frontend-admin/src
```

检查隐藏配置源、反向代理、本地与部署变体、旧密码登录、刷新／注销、启动管理员创建及历史任务文档。不得用仅更新模板替代运行中 realm 的迁移。命令必须在所属仓库执行；找不到路径先更新定位，不创建同名重复模块。

### 7.6 Realistic Validation Plan

使用本地真实 Keycloak、真实应用数据库、浏览器与 HTTP 入口。邮件仅在业务登录测试使用本地收件服务；平台 MFA 必须真实执行。所有身份为合成测试身份。测试与生产实时验证需显式选择环境；无环境时不得宣称上线验收完成。

```yaml
oracles:
  - id: RV-1
    behavior: 用户已登录业务端，随后打开平台管理端
    reviewer: human
    real_entry: FreshAI 业务登录页到管理端 /sign-in，再经真实 OIDC start/callback
    expected: 仍须完成独立管理员登录与多因素认证；业务账号不能进入平台后台
    mock_boundary: 仅业务邮件投递使用本地收件服务；不 mock Keycloak、回调与会话
    tier: R3
    test_layer: user-flow
    required_for_acceptance: true
    presentation: 本地私有审阅包 index.html 内嵌真实独立登录、MFA 与拒绝访问录像
    critical_value_source: 实际浏览器重定向中的 issuer/client 与 IdP 生成的授权码
    must_cross: 浏览器、代理、Keycloak、应用 callback、管理员授权、本地会话与 Cookie 隔离、受保护 API、退出注销及重新认证
    forbidden_bypasses: 手工种入会话、伪造 JWT、直接调用用例、跳过 MFA、备用密码入口、同根域 Cookie 串用、退出后保留管理 realm SSO 静默重登
    fresh_state_probe: 新请求验证管理会话；新浏览器使用业务身份访问管理 API 被拒绝
    final_tree_evidence: 记录两仓库 tree/diff 摘要及镜像摘要、脱敏配置摘要；相关变更后重录
    negative_control: 用真实业务身份及缺少第二因素的管理员尝试管理登录
    expected_fail: 不产生可用管理会话，受保护管理 API 拒绝访问
  - id: RV-2
    behavior: 同一业务用户管理 A 组织，同时作为 B 组织普通成员访问管理操作
    reviewer: verifier
    real_entry: frontend-public 实际组织页面和成员管理 API
    expected: 只能执行 A 组织被授权的操作，B 组织管理操作被拒绝；不获得平台权限
    mock_boundary: 不 mock 组织权限、数据库与会话
    tier: R2
    test_layer: user-flow
    required_for_acceptance: true
    critical_value_source: 真实业务登录身份与通过组织入口创建的成员关系
    must_cross: 业务登录、组织选择、成员 API、授权检查、数据库提交
    forbidden_bypasses: 直接改数据库制造最终权限、仅测 helper、仅凭页面隐藏按钮
    fresh_state_probe: 独立请求读取成员关系，拒绝跨组织写入及平台 API
    final_tree_evidence: FreshAI 最终 tree 与数据库测试基线摘要；权限相关变更后重跑
  - id: RV-3
    behavior: 仅获 FreshAI 授权的平台管理员尝试进入另一应用，或迁移后重用旧管理会话
    reviewer: verifier
    real_entry: 真实迁移入口 dry-run/apply、FreshAI 登录和管理 API、第二个隔离应用实例
    expected: 另一应用拒绝未授权管理员；旧会话与旧身份绑定均不能继续访问管理接口
    mock_boundary: 第二应用使用独立配置和数据库的 FreshAI 测试实例代表通用接入；不 mock 认证授权
    tier: R3
    test_layer: real-entry
    required_for_acceptance: true
    critical_value_source: 迁移前真实旧管理员会话、显式映射清单、新 realm 真实身份
    must_cross: 备份、迁移预览、事务提交、部署配置、会话撤销、两实例管理 API
    forbidden_bypasses: 手工删除旧 cookie、仅验证 issuer 字符串、两应用共享授权库、同邮箱自动绑定
    fresh_state_probe: 新连接读绑定和角色；重放旧会话失败；第二实例拒绝；恢复演练后仍需重新登录
    final_tree_evidence: 两仓库最终 tree、镜像与映射脱敏摘要、迁移及恢复报告；最后变更后重跑
    negative_control: 错误 subject、重复映射、同邮箱业务身份、旧会话和未授权第二应用
    expected_fail: 错误映射不写入；未授权请求不产生平台会话且无管理操作副作用
```

执行路线：先为三个 oracle 编写失败判据并保留红测／拒绝证据，再实现。FreshAI 定向基线：

```sh
uv run pytest tests/api/test_auth_keycloak_oidc.py tests/api/test_auth_user_keycloak_oidc.py
```

zata-ops 本地初始化使用 `just keycloak-local`，同时准备两类 realm。浏览器按 §9.1 演示执行，再按 RV-2、RV-3 验证反例及迁移恢复。FreshAI 实际迁移命令和结果见 Final Reconciliation。

G-1：两套部署示例及本地模板均能初始化双 realm（含 `KC_SPI_ADMIN__ALLOWED_SYSTEM_VARIABLES` 变量展开），精确放行 `KC_REALM`、`KC_ADMIN_REALM` 及可选测试 realm，`master` 与 `/admin/` 不经公网代理；备份恢复后两类 realm 均存在。文档运行 `uv run mkdocs build`；代码实现按两仓库规范运行 `just test`。缺真实依赖属于验证阻塞，不用 mock 结果替代。

### 7.7 External Validation

2026-11-30 核验 Keycloak 26.8.2。核对必需认证执行、首次导入跳过已有 realm、TOTP 和管理会话清除，并通过真实本地入口验证。[Keycloak 认证流与会话指南](https://www.keycloak.org/docs/latest/server_admin/) [Keycloak 导入与备份指南](https://www.keycloak.org/server/importExport) [26.8.2 TOTP 实现](https://github.com/keycloak/keycloak/blob/26.8.2/services/src/main/java/org/keycloak/authentication/requiredactions/UpdateTotp.java)

## 8. Delivery Dependencies

### Delivery Dependencies

- Depends on tasks/issues:
  - none
- Gate type: none
- Sequence: via-main
- Notes: 现有组织能力已在本地实现，不等待旧企业组审计任务。此 PRD 内先完成 zata-ops 通用配置及测试 realm，再完成 FreshAI 适配和迁移演练，最后进行受控切换；业务端不切换 issuer。两仓库提交均须可追溯，缺任何一侧不得宣布整体完成。实现可以分别评审，但不将必要迁移推给未定义后续任务。

新应用模板仅沉淀通用契约和示例，不自动修改身份不明的其他模板仓库；将来接入应用必须按本契约验证。首次实施以 §1、§2 用户确认为前提，本次创建 PRD 不触发上线操作。

## 9. Acceptance Checklist

### 9.1 人读呈递区（Human Review Surface）

主演示脚本（均需真实本地身份服务与应用）：

1. 业务用户完成登录，展示业务首页。
2. 同浏览器打开平台管理端，展示独立登录提示，业务账号不能进入。
3. 内部平台账号登录，展示真实 MFA 挑战；完成后展示已授权管理首页。
4. 退出并尝试不完成 MFA 登录，展示无法进入后台。

| Oracle | 人审结果 | 呈递入口（实施时生成） | 自查 |
|---|---|---|---|
| RV-1 | 业务登录态不代替平台身份，管理员必须完成 MFA | `open config/private/identity-isolation-evidence/index.html`，内嵌演示与实际页面截图 | 检查步骤 2 独立登录及步骤 3 MFA 挑战 |

RV-2、RV-3 与 G-1 为 verifier 检查。该入口已生成，包含合成身份的真实浏览器录屏与截图。素材存放在 Git 忽略的私有目录。

### 9.2 Acceptance Evidence Package

按 RV-1、RV-3、RV-2、G-1 顺序生成报告；每项附 tree、环境、实际入口、结果及失败反例。公开报告只含合成标识，真实部署记录进入私有清单。报告开头包含“人审导航 / Human Review Navigation”，指向 §9.1 相同审阅入口；不存在的证据不勾选。

#### Implementation & Validation

- [x] RV-1：独立登录、MFA 和所有备用入口拒绝证据齐全。
- [x] RV-3：显式映射、旧会话失效、第二应用拒绝及回退演练报告齐全。
- [x] RV-2：跨组织访问与现有业务身份／成员关系完整性报告齐全。
- [x] G-1：本地和两种部署配置、备份恢复及文档构建报告齐全。
- [x] 最终两个仓库的适用测试通过，独立 verifier 核验以上证据链并给出 PASS。

#### Human-Confirmed

- [ ] 用户接受 realm 级隔离的效果及共享实例边界，对应 §2 决策一。
- [ ] 用户接受显式迁移、旧会话撤销和应用独立授权，对应 §2 决策二。
- [ ] 用户已查看 §9.1 实际演示，结果符合使用预期。

#### Delivery Readiness

- [x] 文档、配置与实际行为一致，具体迁移命令已回填，最终证据已向用户呈递。
- [x] Final Reconciliation 已完成；归档按本仓库 AGENTS 的完整验收要求执行，用户确认项不得代勾。

## 10. Functional Requirements

- FR-1：每环境分别设置业务 realm 与平台管理 realm；后者关闭自助注册、业务身份代理和验证码自动建号，并强制 MFA；代理白名单精确放行目标业务与管理 realm（含可选测试 realm），`master` 专用于身份系统运维且不经公网代理。
- FR-2：普通用户与组织管理员共享业务身份；角色按组织判断，不转换为平台身份，不恢复已退役的组织审计授权。
- FR-3：每应用具有独立业务／管理 Client、精确回调和独立凭据；平台 realm 身份不等于应用授权。提供通用接入说明和第二应用实例拒绝验证。
- FR-4：FreshAI 管理登录使用独立 issuer、会话 Cookie 作用域与退出 SSO 注销边界，验证协议和 portal，不保留绕过 MFA 的在线认证路径；不按同邮箱自动建立平台身份绑定。
- FR-5：迁移显式映射管理员身份，支持预览、冲突拒绝、幂等、事务与审计；切换后旧绑定／会话失效，业务用户与组织关系不变；具备演练过的恢复方案。
- FR-6：本地、测试和生产均有配置约定，部署路由白名单精确；同步备份恢复、私有清单、指南和真实入口验收，线上状态单独核验后记录。

## 11. Non-Goals

不建设统一组织服务或中央授权服务；不重做组织产品；不拆出第三套组织管理前端，不重构业务端页面布局，也不在本 PRD 内新增跨前端共享 UI 包；不默认隔离 Keycloak 实例与数据库；不创建 zata-ops 用户界面；不自动改造所有历史应用；不以本 PRD 创建请求授权生产变更。

## 12. Risks And Follow-Ups

- 共享实例仍共享系统级运维与可用性边界；若 §2 选择独立实例，先修订整个部署方案。
- 身份映射错误可能锁住管理员；必须在真实测试环境预演并保留独立身份系统运维恢复通道。
- 旧登录与刷新入口可能绕过隔离；全入口清点及负向验证属于必做项，不列为后续优化。
- 运行中 realm 不因更新导入模板自动变更；现有环境必须执行受控变更与实时核验。
- 当前仅核对仓库，未核验线上管理员数量、会话机制及版本参数；这些是实施勘察项，不是已证实故障。

## 13. Decision Log

| ID | Decision | Chosen | Rejected | Rationale |
|---|---|---|---|---|
| D-01 | 隔离层级 | 同实例独立管理 realm（2026-11-30 对话确认采用推荐方案） | 仅独立 Client；默认独立实例 | 满足身份与会话边界，同时复用部署能力 |
| D-02 | 组织身份 | 业务 realm 加应用内组织角色 | 每组织管理员另建 realm | 同一用户可在多个组织承担不同角色 |
| D-03 | 平台授权 | 各应用本地授权和显式身份绑定（2026-11-30 对话确认采用推荐方案） | 同邮箱自动绑定；realm 登录即全应用授权 | 防止跨身份域及跨应用提权 |
| D-04 | 交付组织 | 单份跨仓库协调 PRD | 两份重复需求；新增中央权限服务 | 此次关键是同一边界的端到端闭环 |
| D-05 | 前端入口边界 | 维持 `frontend-public`（用户+组织管理员）与 `frontend-admin`（平台管理员）两套入口 | 拆出第三套组织管理前端；在本 PRD 内抽跨端共享 UI 包 | 组织管理员与普通用户共享业务身份与高频上下文，拆第三套无额外安全收益；后续若出现重度同款管理视图再单独立项抽共享包 |

### Final Reconciliation

两仓库在各自当前 `main` 实施。zata-ops 提供双 realm 模板、逐应用管理 Client、精确代理规则及本地初始化。FreshAI 启动检查 realm 与生产管理回调域名，按显式绑定签发管理会话，退出时清理 Keycloak SSO，并随当前绑定修订撤销旧会话。独立管理模式停用管理密码与管理 CLI 设备授权。业务身份、组织表和角色沿用现有实现。应用数据库无需变更 schema。

实际迁移入口在 FreshAI 根目录。配置数据库连接、独立管理 issuer、受控管理 API URL 及短期授权后执行：

```sh
uv run python scripts/deploy/migrate_admin_oidc.py --help
uv run python scripts/deploy/migrate_admin_oidc.py <私有映射文件>
uv run python scripts/deploy/migrate_admin_oidc.py <私有映射文件> --apply
uv run python scripts/deploy/migrate_admin_oidc.py <私有映射文件> --restore
uv run python scripts/deploy/migrate_admin_oidc.py <私有映射文件> --restore --apply
```

- RV-1：真实业务登录后进入独立管理登录页，业务账号失败。输入平台密码而未提交 TOTP 时管理 API 返回 401，完成后返回 200。退出确认后 Keycloak 管理 API 显示该次 SSO 会话已清除，重新登录仍需 TOTP。旧入口真实签发的 CLI grant 在原管理 API 返回 200，切换后重放同一 grant 返回 401。
- RV-3：真实旧业务 realm OIDC 会话在迁移后、回退后及重新应用后均返回 401。旧密码会话和撤销的新格式会话也未恢复。第二实例使用独立数据库和 Client，平台账号访问管理 API 返回 401。重复应用变更数为 0，错误和重复映射被拒绝。
- RV-2：通过真实业务端创建组织并邀请成员。同一用户在 A 组织管理操作返回 201，在 B 返回 403，平台 API 返回 401。数据库比对确认迁移演练前后业务账号、组织和成员关系一致。
- G-1：本地初始化重复通过。两个 Compose 变体均启动实际镜像，并用真实 Traefik 测试精确路径。空测试变量配置回退到对应 realm。PostgreSQL 恢复库在关闭导入时提供两个 issuer。镜像构建中的 9 个 provider 测试通过。
- zata-ops `just test` 184 通过、2 跳过。FreshAI 用隔离设置运行 `just test`，867 通过。管理端退出组件测试 2 项、TypeScript 检查、两仓库 lint 和严格 MkDocs 构建通过。FreshAI 本机原有同 realm 设置触发了新的启动隔离校验，复跑使用隔离环境变量。
- 最终文件及镜像摘要见私有审阅包的 `source-digests.txt`。本地复现使用合成账号和测试数据库。正式环境的域名、TLS、凭据、管理员清单与迁移须在独立上线窗口核验。
- 独立 verifier 核验 RV-1、RV-2、RV-3 和 G-1 的本地证据并给出 PASS。
- 人审使用 §9.1 入口。用户确认项保留，PRD 在全部验收完毕后归档。

### Change Log

- 2026-11-30：创建；依据本地部署模板、FreshAI 身份绑定实现及现有组织 PRD，明确统一契约与首个应用落地范围。
- 2026-11-30（修订）：记录用户在对话中确认 §2 推荐决策；补充两套前端边界（不拆第三套）、测试/生产管理 realm 代理白名单、环境变量展开白名单、OIDC 注销与 Cookie 隔离，以及相关文档口径对齐要求。
- 2026-11-30（实施）：完成双 realm 模板、FreshAI 认证隔离、迁移回退与本地真实入口验证，生成私有证据包。
