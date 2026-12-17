# mb-casd —— 迈博药业 IAM 中台

基于 Casdoor 的 IAM 中台（官方镜像 / 品牌化 / Postgres / OIDC+PKCE / 仅中文）。

## 快速开始

1. `cp .env.example .env` 并填写口令与 `CASDOOR_TAG`
2. `docker compose up -d`
3. 管理台：http://localhost:8000 （内置 admin，首次请改口令）
4. **加固（每次部署后必做）**：关闭内置应用 `app-built-in` 的公开注册（built-in 组织用户即全局管理员，见 ADR-0002）

   ```bash
   export CASDOOR_ENDPOINT=http://127.0.0.1:8000 CASDOOR_CLIENT_ID=... CASDOOR_CLIENT_SECRET=...
   python3 scripts/harden.py --backup-dir ./backups
   python3 scripts/harden.py --check   # 已加固时退出码 0
   ```

5. **登录页主题同步（MBERP Swiss Clinical v2）**：种子初始化（`init_data/init_data.json`）已内置 Swiss Clinical v2 主题色（`#1E466B`）、`6px`/`4px` 几何圆角与克制边框样式（源文件 `assets/swiss-clinical-login.css`）。对已初始化的实例（`initDataNewOnly=true` 不覆盖既有记录），可通过受控管理脚本只读核对或幂等同步主题字段（严禁触碰任何认证/OIDC/CORS/会话配置）：

   ```bash
   python3 scripts/apply_theme.py --check
   python3 scripts/apply_theme.py --backup-dir ./backups
   ```

密码全局撤销的安全候选构建及验收见 [ADR-0006](docs/decisions/0006-password-revocation-backport.md)。未完成隔离验收前不视为已部署。

## 接入上层应用

见 `docs/apps/<app>.md`：`mp-pm`（CMC 项目管理系统，首个试点）、`maibo-portal.md`（员工门户 `maibo-portal`）、`dikw.md`（论文知识库 `dikw-kb`，dikw-mbweb）、`dikw-web.md`（知识库管理工作台 `dikw-web`）。这 4 个应用共用 IAM 会话，输一次密码即可进入全部有权限的应用（ADR-0004）。OIDC 端点：

- 授权：`/login/oauth/authorize`
- 令牌：`/api/login/oauth/access_token`
- JWKS：`/.well-known/jwks`

## 端口

- Casdoor 8000 / mp-pm 后端 8080 / mp-pm 前端 5175

## 设计与决策

- 设计 spec：`docs/superpowers/specs/2026-06-28-mb-casd-iam-design.md`
- CDN/内网取舍：`docs/decisions/0001-static-assets-cdn.md`
- 关闭内置应用公开注册：`docs/decisions/0002-disable-builtin-signup.md`
- 服务端 OIDC 调用走同名 TLS 代理：`docs/decisions/0003-server-side-oidc-via-iam-proxy.md`
- 开启 IAM 会话复用（单点登录）：`docs/decisions/0004-signin-session-sso.md`
- 把 guo.admin 设为 mabpharm 组织管理员：`docs/decisions/0005-mabpharm-org-admin.md`

## 部署机上的 iam-proxy

部署机访问不了公网 `iam.openlims.ai`，上层应用的服务端 OIDC 调用（discovery / token / JWKS）经同名 TLS 代理走内网。部署和接入方法见 [`deploy/iam-proxy/README.md`](deploy/iam-proxy/README.md)。

### v4 候选兼容验证（未部署）

固定 v4.25.0 补丁、受限本人接口与回退边界见 [ADR-0007](docs/decisions/0007-v4-revocation-scoped-policy.md)，复跑入口见 [协议回归](tests/iam_v4/README.md)。默认运行版本不自动切换；本地结果及限制见[候选验证](docs/verification/pr-candidate-20261105.md)。

门户带凭据跨域登录的精确 HTTPS 来源配置见 [ADR-0008](docs/decisions/0008-credentialed-portal-origins.md)，[验证记录](docs/verification/credentialed-origins-20261114.md)。配置默认为空，不自动改变运行镜像或信任范围。

DCR 客户端内部标签与用户登录标签白名单隔离见 [ADR-0009](docs/decisions/0009-dcr-signin-tag-isolation.md)。
