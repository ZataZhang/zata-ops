# Keycloak 统一身份中心

模板派生的各个应用共用一个 Keycloak 作为身份中心（IdP）：每个应用在业务 realm 中登记为一个 OIDC Client，用户只维护一个账号；应用继续保留自己的会话、用户表和业务权限，只把“确认用户是谁”交给 Keycloak。

部署文件位于 `deploy/keycloak/`，包含普通 VPS 与 Dokploy 两份 Compose、空白环境变量模板和首次导入用的 realm 配置；不包含服务器地址或真实凭据。安装、凭据、备份与升级步骤见 `deploy/keycloak/README.md`。

## 部署决策

| 决策 | 取值 | 原因 |
|---|---|---|
| 版本 | Keycloak `26.8.2`，PostgreSQL `17.11` | 锁定镜像版本，升级时先读官方升级说明并备份 |
| 节点 | 单节点，`KC_CACHE=local` | 不需要高可用；默认集群缓存会在重启时先尝试加入数据库里登记的旧节点，拖慢启动 |
| TLS | 在 Traefik 终止，Keycloak 内部走 HTTP 8080 | `KC_HTTP_ENABLED=true` 与 `KC_PROXY_HEADERS=xforwarded` 配合反向代理 |
| 公网路径 | 只放行 `/realms/<realm>/` 与 `/resources/` | master realm、`/admin/`、管理端口 9000 不经过代理 |
| 管理后台 | 绑定 `127.0.0.1:18180`，经 SSH 隧道访问；首次部署后把 master realm 的 Frontend URL 设为该隧道地址（命令见 README） | 与 nacos 的 Console 一致；端口避开本机 nacos 开发实例占用的 18080 |
| 数据库 | 独立 PostgreSQL，绑定 `127.0.0.1:15432` | 账号数据与业务库隔离；回环端口供 `zata-ops db backup` 使用 |

环境变量 `KC_PUBLIC_HOST` 只填主机名，约定为 `auth.<根域名>`。共享 Keycloak 登录页由 `shared-otp-authenticator` 提供密码、邮箱验证码和短信验证码入口；SMTP 配置在 Keycloak 管理后台（Realm settings → Email，保存在 Keycloak 数据库），阿里云短信凭据只配置在 Keycloak 容器。各应用只保存自己的 OIDC client secret，并在 callback 时按自身注册策略创建本地账号。

## 环境划分

| 环境 | Keycloak | 说明 |
|---|---|---|
| 本地开发 | `just keycloak-local` 启动的本机实例与 Mailpit | 与线上同镜像、同 realm 模板；验证码邮件进 Mailpit，不发短信 |
| 自动化测试 | 应用自带的本地 OIDC 替身 | 不依赖外部服务 |
| 测试环境 | 独立业务与平台管理 realm | 用户与配置隔离；插件和主题与生产共用，Keycloak 改动先在本地验证 |
| 生产 | 业务与平台管理 realm | 平台账号独立创建并使用密码和 TOTP |

测试环境不要直接接入生产 realm：测试应用会拿到真实用户的身份信息，测试账号也会混入生产用户。需要正式预发布 Keycloak 改动时，再把测试环境换成独立实例。

## realm 结构

`realm/realm.json` 定义业务 realm，名称取自必填变量 `KC_REALM`，没有默认值。Keycloak 要求导入文件名为 `<realm>-realm.json`，所以 compose 按 `KC_REALM` 命名挂载目标；文件名与 realm 名不一致时 Keycloak 会拒绝启动。登录页标题取自 `KC_REALM_DISPLAY_NAME`，不填时与 realm 名相同；和 realm 文件的其他内容一样，只在首次导入时生效。浏览器 flow 使用 `shared-browser`：先检查 Keycloak SSO Cookie，再进入中性登录主题 `shared`，由共享 Authenticator 处理密码、邮箱码和短信码。Cookie 和共享 Authenticator 都是 alternative execution，让已有 Realm 会话能跳过凭证页。

- 团队用组表示，放在 `/teams` 下，例如 `/teams/platform`。
- 启用暴力破解防护，密码至少 12 位。
- 每个应用和环境独立登记 confidential OIDC client，回调 URI 精确匹配；`realm/clients/freshai-user.json` 是 FreshAI 普通用户 client 模板。应用需要专属登录文案时，新建继承 `shared` 的子主题并在 Client 的 Login theme 中选择它；子主题定义 `sharedConsentNotice` 时，登录页按 Client 的 Home URL 显示 `/terms` 与 `/privacy` 条款链接，未设置 Home URL 则不显示。FreshAI 使用 `freshai` 子主题。平台管理端的身份和应用授权见下方“应用管理端接入”。
- 邮箱验证码和 Keycloak 注册验证依赖 SMTP。运行中的 realm 不会解析 SMTP 设置里的 `${...}`，部署后须在后台填写实际值，之后改邮箱也在后台改；发信失败时日志只记渠道和异常类型。登录页默认中文，可切换英文；手机号验证码由 Keycloak custom authenticator 调用阿里云 Dypnsapi。FreshAI 等应用容器不发送共享登录验证码。错码次数和每 IP 请求配额使用原子过期槽位；每次重发生成独立挑战键，避免并发重发时旧验证码消费新挑战。
- 新用户只通过验证码登录自动注册；Keycloak 自带注册页不收集已验证联系方式，realm 的注册流程绑定为只含 Deny Access 的 `shared-registration-disabled`。
- 首次登录只收集实际选择并验证的联系方式；部署后用 `kcadm.sh update users/profile -r <realm> -f realm/user-profile.json` 将邮箱、名字和姓氏设为可选，避免手机号新用户被默认 User Profile 要求补填邮箱。该文件同时声明短信登录写入的 `phone_number`（`+86` 加 11 位号码）和 `phone_number_verified`，仅管理员可在用户详情页查看，用户本人不可查看或修改。邮箱验证码新建的用户以邮箱为用户名，短信验证码新建的用户以 E.164 手机号（如 `+8613800000000`）为用户名，管理后台默认搜索框可按号码片段查找（`*13800*`）；用户名会以 `preferred_username` 出现在各应用的令牌中。
- 开发应用的 OIDC 登录时，用本机 Keycloak 实例测试，不往生产 realm 放开发用 client。
- 更换绑定邮箱或手机号后，原用户名仍可保留旧联系方式。验证码通过后，如果该联系方式无法匹配可登录的账号，但已占用用户名或邮箱，登录页会提示用户使用当前绑定的邮箱或手机号。验证码登录仍以当前绑定关系为准。
- 对选择 `freshai` 登录主题的 OIDC client，邮箱验证码通过后的上述冲突由 Keycloak 通过协议回传 `access_denied`、`error_description=freshai_email_login_unavailable` 与原有 `state`，具体注册规则由 FreshAI 自己显示。其他主题和短信验证码沿用共享页面提示。发布时先更新 FreshAI 的回调与登录页，再更新共享 Keycloak 镜像。

realm 文件只在 realm 不存在时导入，之后的改动先改文件并审查，再用 `kcadm.sh` 应用到线上，步骤见 README。

共享登录页提交表单后会拦截同一页面上的后续提交，包括验证码验证与重发之间的重复操作。登录操作已过期时，页面提供重新开始入口。FreshAI 主题使用 client 的 Home URL 返回应用开启新的 OIDC 事务，其他共享主题使用 Keycloak 的流程重启入口。

## 新应用接入

1. 在管理后台为应用的每个环境新增一个 Client，按下方模板设置。仓库保存可复用的 Client 模板（如 `freshai-user.json` 和 `platform-admin.json`）；线上 Client 以 Keycloak 数据库为准，由 `just keycloak-backup` 备份。
2. 把该应用的客户端角色授给需要访问它的团队组（组的 `clientRoles`），用户随组获得角色。
3. 应用侧配置 issuer（`https://<KC_PUBLIC_HOST>/realms/<KC_REALM>`）、Client ID 与 Client Secret；Client Secret 只放在部署环境。
4. 应用用 `(iss, sub)` 映射本地用户，不用邮箱当主键。各应用继续在本地管理用户状态和业务权限；共享 Realm 的组或角色不会自动提升 FreshAI 的管理员权限。

### Client 模板

应用内能做什么用客户端角色表示（`user`、`admin`）。Keycloak 默认只把客户端角色写进 Access Token，模板里的映射器把本应用的角色写进 ID Token 的 `resource_access.<client>.roles`，应用登录回调直接读取。客户端强制 PKCE（S256），关闭隐式流程与密码直连授权。`<app>` 与回调地址按应用替换；`secret` 留空由 Keycloak 生成，再从管理后台复制到应用的部署环境。

```json
{
  "clientId": "<app>",
  "protocol": "openid-connect",
  "publicClient": false,
  "standardFlowEnabled": true,
  "implicitFlowEnabled": false,
  "directAccessGrantsEnabled": false,
  "redirectUris": ["https://<app 域名>/auth/oidc/callback"],
  "webOrigins": ["+"],
  "attributes": { "pkce.code.challenge.method": "S256", "post.logout.redirect.uris": "+" },
  "protocolMappers": [{
    "name": "client roles in id token",
    "protocol": "openid-connect",
    "protocolMapper": "oidc-usermodel-client-role-mapper",
    "config": {
      "usermodel.clientRoleMapping.clientId": "<app>",
      "claim.name": "resource_access.<app>.roles",
      "jsonType.label": "String",
      "multivalued": "true",
      "id.token.claim": "true",
      "access.token.claim": "false",
      "userinfo.token.claim": "true",
      "introspection.token.claim": "true"
    }
  }]
}
```

客户端角色写在 realm 文件的 `roles.client.<app>` 下，例如 `[{"name": "user"}, {"name": "admin"}]`。

## 应用管理端接入

业务用户与组织管理员使用业务 realm。每个环境另外配置 `KC_ADMIN_REALM` 作为平台管理员身份域。可选的 `KC_TEST_REALM` 和 `KC_TEST_ADMIN_REALM` 分别开放已创建的测试 realm 路由，各 realm 名必须唯一。配置为空时只放行对应的正式 realm。身份中心运维使用经隧道访问的 `master`，公网路由屏蔽该 realm 和管理控制台。

1. 先备份 Keycloak 数据库。部署更新后，启动导入只创建缺失的业务和管理 realm。已有 realm 通过管理 API 校验和受控更新，禁止在管理 realm 运行共享登录升级脚本。
2. 通过管理控制台为每个应用在业务 realm 创建业务 Client，在管理 realm 创建独立的 confidential Client。管理 Client 可从仓库模板 `deploy/keycloak/realm/clients/platform-admin.json` 导入。模板使用示例域名，须替换 Client ID、回调及注销回跳的完整 URL，随后生成独立 Client secret。仅开放 Standard Flow，要求 PKCE S256。
3. 内部创建平台账号，完成密码和 TOTP 登记。管理 realm 关闭自助注册、邮箱重置、身份代理和共享验证码流程。新账号初次登记 TOTP 应通过受控交付完成，再批准应用绑定。
4. 应用配置独立的 `ADMIN_OIDC_ISSUER`、Client ID、secret 和回调，使用独立管理域名与仅限该主机的 Cookie。校验 state、nonce、PKCE、签名、issuer 和 audience。应用按审核的 `(issuer, subject)` 绑定授权，每个应用分别审批。退出时清理本地管理 Cookie，并在浏览器完成 Keycloak 注销确认。
5. FreshAI 切换使用其仓库的 `scripts/deploy/migrate_admin_oidc.py` 预览和应用显式映射。先备份应用数据库并停用旧管理入口，再应用映射和管理 issuer 配置。请按 FreshAI 认证指南执行迁移、验证旧会话失效，以及在维护期间反向预览并恢复。
6. 从真实业务登录态验证管理端要求独立密码和 TOTP。验证未绑定账号、业务账号、旧会话及仅获其他应用授权的账号均被拒绝。业务登录与组织角色使用原入口回归。

本地使用 `just keycloak-local <业务端 URL> <管理端 URL>` 配置两套 Client。现有本地开发容器如果把开发数据库留在容器层，升级重建前需先保存所需数据。生产和测试应用配置分别保存在各自的私有环境中。

2026-11-30 核验，Keycloak 26.8.2 本地镜像可展开两个 realm 的配置并完成首次导入。现有 realm 跳过导入、PostgreSQL 备份及管理会话维护参见 [Keycloak realm 导入指南](https://www.keycloak.org/server/importExport) 和 [Keycloak 认证流程与会话指南](https://www.keycloak.org/docs/latest/server_admin/)。

## 验证记录

本机按 `compose.yaml` 启动（Docker 网段已耗尽，测试时两个容器改挂已有网络，不改 Keycloak 配置）：

- realm 首次启动导入成功，重启后跳过导入，测试用户保留。
- 发现文档、JWKS 可访问；生产 hostname 配置下 issuer 为 `https://<KC_PUBLIC_HOST>/realms/<KC_REALM>`。
- 用按上面模板配置的临时测试客户端，经真实登录页跑通授权码 + PKCE：`/teams/platform` 成员的 ID Token 带 `admin`、`user` 角色，无组用户不带角色。该测试客户端已从 realm 文件移除。
- 负控：未登记的回调地址返回 `Invalid parameter: redirect_uri`；不带 PKCE 的请求被拒绝（`Missing parameter: code_challenge_method`）。
- 非默认 realm 名（`KC_REALM=dewell`）：导入文件按 realm 名挂载，导入成功，issuer 为 `https://<KC_PUBLIC_HOST>/realms/dewell`。
- 健康检查只认 `/health/ready` 的 200：启动期间保持 starting，变为 healthy 时发现文档已可访问。
- 管理后台经隧道打开时，master realm 默认仍用公网地址认证，而公网屏蔽了 master realm，页面报 `Timeout when waiting for 3rd party check iframe message`；把 master realm 的 `frontendUrl` 设为隧道地址后，管理后台的 `authServerUrl` 变为隧道地址，业务 realm 的 issuer 不变。
- 恢复演练：`pg_dump` 导出后恢复到新数据卷，Keycloak 在新卷上启动，原有用户与登录流程均正常。
- `KC_CACHE=local` 之前，重启后的容器会先尝试加入上一个容器登记的集群节点，约 20 秒后才放弃；改为单节点缓存后不再出现该等待。

未在本机验证：Traefik 路径过滤、Let's Encrypt 证书与 Dokploy 部署，需在目标服务器上线时确认。

## 已有 Realm 的共享登录升级

在 Docker 主机的仓库目录运行 `python3 scripts/keycloak/upgrade_shared_login.py
--container <容器> --realm <Realm> --snapshot <私密快照路径>` 默认只做检查和预览。
显式加 `--apply` 后创建/校验共享流程、绑定主题并开启自注册；`--rollback --apply`
按原快照恢复。命令要求先部署自定义镜像并使用容器内 Admin CLI 登录。
完整登录、执行及恢复命令见仓库 `deploy/keycloak/README.md` 的
“Upgrade an existing realm with one configuration command”。此命令不负责镜像发布和短信/邮件凭据配置。
