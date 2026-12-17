# ADR-0009：DCR 内部客户端标签与用户登录标签白名单隔离

## 背景

在固定官方 Casdoor v4.25.0 中，`application.Tags` 同时承担两项语义：

1. **客户端最小权限分类**（`object/user_util.go:IsDynamicClient` / `GetAppUser`）：应用包含 `"dcr"` 或 `"cimd"` 标签时被视为受限动态客户端，其 `client_id` / `client_secret` 不会隐含获得组织管理员权限（见 [ADR-0007](0007-v4-revocation-scoped-policy.md)）。
2. **非管理员用户登录白名单**（`object/check.go:CheckApplicationSignin` 与 `object/application_util.go:GetApplicationsByUser`）：只要 `len(application.Tags) > 0`，所有 `is_admin = false` 的用户都必须满足 `util.HasTagInSlice(application.Tags, user.Tag)` 才能登录。

这导致保留 `tags = ["dcr"]` 的受限应用（如主数据 `maibo-mdm`、`maibo-mdm-pm-delegation`、`maibo-mdm-signature`）只放行组织管理员，却拒绝 `tag = "staff"` 或 `tag = ""` 的正常非管理员业务用户（如 `dap`、`xj`、`guo.cmc` 及门户新建账号），报错「用户的标签不在该应用的标签列表中」。

## 决策

保留固定官方源码、v11 密码撤销／本人策略补丁与 CORS 补丁，叠加最小标签隔离补丁 `patches/casdoor-4.25.0-dcr-signin-tags.patch`：

- 新增 `util.FilterSigninApplicationTags` 与 `util.IsUserAllowedByApplicationTags`：在用户登录及应用列表过滤校验 `application.Tags` 前，剔除内部动态客户端类型标记 `"dcr"` 与 `"cimd"`。
- `object/check.go:CheckApplicationSignin` 与 `object/application_util.go:GetApplicationsByUser` 改为调用 `util.IsUserAllowedByApplicationTags`。
- `IsDynamicClient()`、`GetAppUser()` 及所有 DCR / CIMD 安全边界继续直接读取原始 `application.Tags`，**绝不降级 DCR 客户端为普通客户端**。
- 当应用除 `"dcr"` / `"cimd"` 外另配置了业务标签（如 `["dcr", "vip"]`）时，原有用户标签白名单限制继续严格生效。

## 验证

- 构建阶段执行 `go test ./util/slice.go ./util/application_signin_tags.go ./util/application_signin_tags_test.go`（15 项单元测试）。
- 新增合成协议回归 `tests/iam_v4/run_dcr_tags.py` 并纳入 CI `v4-backport` 作业，验证：
  - `tags = ["dcr"]` 应用允许 `isAdmin = false` 且 `tag = ""` / `tag = "staff"` 的用户完成密码登录及 SSO 快速续登；
  - `tags = ["dcr", "vip"]` 应用仍拒绝 `tag = ""` 与 `tag = "staff"`，仅放行匹配 `vip` 的用户；
  - `tags = ["dcr"]` 客户端凭据请求 `/api/get-users` 仍被拒绝，最小权限隔离保持不变。
