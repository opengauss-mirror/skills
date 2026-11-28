# K8s + Supabase 部署

## 仓库文档

- 配套 Supabase 源码根目录的部署 `README.md` 是宿主机部署的主指南，覆盖 Operator、证书、配置、构建和验收。
- 配套 Supabase 的 `services/branch-control-plane/README.md` 补充镜像封装、手动部署、`branchctl`、SQLite 接管和 64 KiB 页节点。实现入口在 `apps/studio/studioctl.sh` 与 `services/branch-control-plane/deployment/{studio-host.sh,deploy.py}`。确认目标版本包含这些入口并支持 `BRANCH_PROVIDER=supabase-k8s`。
- Neon 官方分支 `neon_release_9129` 的 Kubernetes 指南使用 `quick-start-branching.sh` 和 `k8s_local`，适用于独立 Kubernetes 部署。需要 Studio 联动时，使用本流程所需的配套 Supabase 版本与数据面镜像，版本或镜像来源缺失时先向用户确认。[Neon 官方 Kubernetes 指南](https://gitcode.com/opengauss/neon/blob/neon_release_9129/deployment/deploy_k8s/README.md)

## 目标与前置检查

1. 明确 Studio 宿主机、Kubernetes context、命名空间、栈前缀、存储节点和 Pod CIDR。沿主指南核对 ARM64 Linux、Kubernetes 1.32 或以上、Helm 3、Flannel、CoreDNS、节点 Ready 和权限。检查已有 `DBResourcePool`，按当前 `deploy.py` 的唯一匹配规则和 Operator 版本判断能否共存。已有就绪 Operator 直接复用。全新集群按主指南安装其公开发行版，适配留在 Supabase 的部署入口。
2. 准备与目标节点和两个仓库版本匹配的存储与计算镜像。一键流程使用镜像内的二进制和脚本，存储镜像包含 `opengauss_proxy`。在目标节点的 Kubernetes 运行时核对实际 tag、架构和可用性。使用容器归档时，按控制面文档设置 `K8S_IMAGE_ARCHIVE`。一键导入要求在目标节点执行，并用 `zstd` 和 `ctr -n k8s.io` 导入。构建机与运行机页大小不同时，按控制面文档核对 jemalloc 目标，64 KiB 页对应 `lg-page=16`。
3. Supabase 宿主机按仓库要求准备 Node 22、pnpm 10.24.0、Rust stable、protoc、pkg-config、Python/PyYAML、OpenSSL 和 kubectl。确认宿主机能到 Kubernetes API、CoreDNS、Operator API 和分支服务，Pod 能到 `K8S_CONTROL_PLANE_ADDRESS`。
4. 按主指南第 3 节准备 Proxy 证书。SAN 要覆盖 `*.<K8S_PROXY_DOMAIN>`，分支域名须解析到 Proxy 入口。自签 CA 用 `K8S_PROXY_CA` 配给 Studio，并提供给预期的数据库客户端。

使用配套发布提供的镜像清单核对实际标签、镜像架构和 digest。使用离线归档时按发布清单核对 SHA-256。需要源码重建镜像时，按该配套版本的构建说明准备包含 Proxy、存储和计算运行文件的产物。

## 在新栈启动 Studio + K8s

从 Supabase 仓库根目录进入 `apps/studio`，按主指南从 `.env.example`、`studio-k8s.example.sh` 创建配置，已有文件先核对并复用。将 `.env.local` 的 `STUDIO_PG_META_URL` 指向 Studio 实际端口的 `/api/self-hosted`。在 `.studio-k8s.local.sh` 或 `STUDIO_K8S_CONFIG` 指定的文件中填写目标参数。

重点核对 `K8S_HOME` 为私有绝对路径、`K8S_CONTEXT` 等于 kubectl 当前 context、`K8S_EXISTING_NAMESPACE` 与实际命名空间状态一致、镜像和证书路径可读。命名空间已存在时填 `1`，由脚本创建时填 `0`。控制面地址填 Pod 可达的宿主机 IPv4 和端口。非交互启动前按文档通过 `studioctl.sh admin-password` 初始化 Studio 本地分支管理员。

```bash
./studioctl.sh build
./studioctl.sh start
./studioctl.sh status
kubectl --context "$KUBE_CONTEXT" -n "$BRANCH_NAMESPACE" get pods,svc,dbresourcepool,pvc
```

示例中的 `KUBE_CONTEXT` 与 `BRANCH_NAMESPACE` 由当前 shell 设置为实际部署值。首次启动会准备宿主机运行目录、启动控制面、部署存储与计算资源、等待主计算就绪并登记 `main`，最后启动 Studio。多个资源名带 `K8S_STACK_PREFIX`，检查时用实际名称。

## 验收与恢复

1. 核对宿主机 Studio 和控制面状态，以及 Operator、Proxy、主计算、存储服务、计算池和 PVC。Studio 默认监听 `127.0.0.1:8082`，远程访问按主指南建立 SSH 转发。
2. 打开 `/project/default`，用本地分支管理员加载分支列表，在 `main` 的 Table Editor 读 schema。创建子分支时保持 oggit 关闭，在子分支 SQL Editor 执行 `SELECT 1;`，再验证数据继承和写入隔离。
3. 需要验证独立客户端时，按控制面 README 的 `branchctl branch connect` 或 Studio 连接面板取得子分支 Proxy 域名，使用支持该连接方式的客户端，配置 CA 与 `sslmode=verify-full`，验证分支连接和查询。
4. 错误时查看 `./studioctl.sh logs`、`apps/studio/.release/`、目标 namespace 中相关 Pod 日志与事件。Studio 查表失败先查 `STUDIO_PG_META_URL`，池分配失败先查 Operator API 连通性和资源规格，证书错误查域名解析、SAN 与信任链。

同一目标的首次启动失败，核对已创建资源后可用原配置和 `K8S_HOME` 重试。日常 `studioctl.sh stop` 只停宿主机进程，K8s 资源继续运行。宿主机 SQLite 位于 `K8S_HOME/control-plane/state/control-plane.sqlite3`，分支登记同步到 K8s Secret，计算池 PV 使用 `K8S_HOME/data/compute-pool`，回收策略为 Retain。

迁移已有分支或手动部署时，使用控制面 README 的「手动部署与 SQLite 接管」或「封装镜像部署」。同一批分支使用单活动控制面。迁移前核对在途操作与原身份材料，做 SQLite 一致性备份。手动 `deploy.py` 默认只渲染，`--client-dry-run` 校验客户端清单，`--apply` 才会变更集群。控制面主机版与 Pod 版按对应章节准备镜像、凭据和状态目录。
