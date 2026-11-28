# Docker Compose 部署

## 仓库文档

读取 Neon 仓库 `deployment/deploy_docker/README.md` 的快速开始、对象存储、配置和访问章节，以及 `docker-compose/README.md` 的日常启停、endpoint、timeline 和数据路径章节。对照 `deployment/deploy_docker/{install.sh,deploy.sh,deploy.env}`。Docker 使用 `docker_control_plane` 和 `docker_local`。[官方 Docker 部署指南](https://gitcode.com/opengauss/neon/blob/neon_release_9129/deployment/deploy_docker/README.md)

## 安装与部署

1. 准备 Linux、Docker、Compose v2、curl、Python 3。按仓库文档准备至少 8 GB 内存和 20 GB 磁盘。用 `uname -m` 选择 `arm`（aarch64）或 `x86`（x86_64/amd64）。检查 Docker 权限、镜像来源的可达性、端口、磁盘、现有容器与 Compose 项目名。
2. 在独立工作目录下载并执行官方发布分支的 `install.sh`，它会把运行文件下载到 `openGauss-branching-deploy/`。选择其他发布引用时，让下载 `install.sh` 的地址与运行时的 `RAW_BASE_URL` 使用同一仓库和引用。已有部署目录的 `deploy.env` 会被安装脚本覆盖，更新时先备份配置或在新目录下载。
3. 进入 `openGauss-branching-deploy/`。在 `deploy.env` 中核对 `COMPOSE_PROJECT_NAME`、`OG_VERSION`、端口、pageserver 和 safekeeper 数量，并确认是否创建默认 tenant 和 endpoint。全新实例使用默认 `INIT_FORCE="must-not-exist"`。
4. 默认远端存储为宿主机 `localfs`。使用 S3 时按 README 的「对象存储部署」填写 endpoint、bucket、region 和两个不同的 prefix，并通过 `object_storage.env.example` 创建独立的凭据文件。先确认 bucket 已创建、容器可访问 endpoint、凭据能读写指定 prefix。已有数据从 LocalFs 切换到 S3 需要单独迁移。

第 2 步可使用以下命令下载部署文件。

```bash
raw_base=https://raw.gitcode.com/opengauss/neon/raw/neon_release_9129
curl -fsSL "$raw_base/deployment/deploy_docker/install.sh" -o install.sh &&
  RAW_BASE_URL="$raw_base" bash install.sh
```

以下以 ARM 为例，按实际镜像来源执行一种命令。

| 镜像来源 | 在部署目录执行 |
| --- | --- |
| 脚本配置的发布仓库 | 确认 `SKIP_PULL=false`，执行 `bash deploy.sh arm`。脚本按架构拉取并设置本地标签。 |
| 已构建或离线导入 | 确认匹配架构的 `og_storage:latest` 和 `og_compute:latest` 已在目标 Docker 中，执行 `bash deploy.sh arm --skip-pull`。 |

跳拉取时先用 `docker image inspect` 查看实际架构与 image ID。完全离线时，还需从同一发布引用预先准备安装脚本所下载的运行文件。需要源码构建镜像时，对照 Neon 仓库根目录的 `Dockerfile.arm`／`Dockerfile.x86`（存储）与 `compute/compute-node-opengauss.arm.Dockerfile`／`compute/compute-node-opengauss.x86.Dockerfile`（计算），读取当前分支 Dockerfile 的构建参数、上下文和第三方库要求。构建和验证时保留当前运行环境使用的标签。

## 验收与恢复

```bash
./docker-compose/bin/docker_local status
./docker-compose/bin/docker_local endpoint list
./docker-compose/bin/docker_local endpoint status main
```

默认 main SQL 入口是 `127.0.0.1:55433`，HTTP 为 `3080`，控制面为 `8080`，按 `deploy.env` 的实际值核对。用 openGauss 客户端连接 `main` 执行 `SELECT 1;`。如宿主机没有客户端，可使用 `docker-compose/README.md` 的容器内 `gsql` 命令，再从预期的访问端确认端口映射可用。

分支测试按 `docker-compose/README.md` 执行 `docker_local timeline branch`、`endpoint create` 和 `endpoint start`。给子分支分配独立 SQL 和 HTTP 端口。

启动中断后先检查 `docker_local logs --tail 100`、pageserver 注册状态和已有 tenant／endpoint，再续跑缺失步骤。已有环境使用 `docker_local start` 恢复。需要停止整套服务并保留数据时，使用 `docker_local stop --include-control-plane`。运行状态与数据目录见 `docker-compose/README.md`，包括 `.neon/control_plane/docker_local.json` 和生成的服务 override。
