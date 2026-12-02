---
name: opengauss-branching-deploy
description: 安装、部署和验收 openGauss 数据分支环境。用于 neon_proxy 本地源码编译和 neon_local、Docker Compose 一键部署，以及 Supabase Studio + K8s 数据分支、Proxy 和 openFuyao 计算池部署。
metadata:
  category: release
  tags: [opengauss, neon, docker, kubernetes, supabase]
---

# openGauss 数据分支部署

## 选择入口

| 用户目标 | 流程 |
| --- | --- |
| 改动源码后编译，在 Linux 上本地运行并验证分支 | [本地源码编译](references/local-build.md) |
| 用发布镜像或已有镜像运行单机 Docker 分支环境 | [Docker 部署](references/docker.md) |
| 在 K8s 上使用计算池和 Proxy，通过 Supabase Studio 管理分支 | [K8s + Supabase 部署](references/k8s-supabase.md) |

常规单实例 openGauss 安装请使用对应的安装手册。

用户指定方式时，读取对应流程。只请求方案时给出命令、参数和验收步骤。请求实际部署时，以用户选定的目标运行。

## 源码与部署目标

- 本地编译和 Docker 默认以官方发布分支 `neon_release_9129` 为源码和文档基准。用户指定其他版本时，使用该版本的文档、脚本与配套镜像。[openGauss Neon 官方分支](https://gitcode.com/opengauss/neon/tree/neon_release_9129)
- K8s + Supabase 使用用户提供的配套 Supabase 源码或发布物，要求包含分支控制面、Studio 联动入口和相匹配的数据面镜像。仓库文档路径以对应的源码根目录为基准。

实际部署前，从用户给出的目标核对主机或 kube context、源码版本或镜像、端口、数据目录，以及环境是全新还是已有实例。

记录 `git rev-parse HEAD`、`git status --short` 和相关子模块实际 commit。构建或启动前保留已有工作区修改和数据。初始化命令仅用于确认是新实例的目录。对已有环境优先走状态检查、日常启停或仓库的接管流程。

## 验收与交付

- 确认存储、计算与所选控制面就绪，并从实际使用的客户端连接，执行 `SELECT 1;`。
- 在允许写入的测试环境验证分支语义。在 `main` 建唯一命名的测试表并提交一条数据，从 `main` 创建子分支，在子分支读到该行并修改，再回到 `main` 确认原值。记录主、子分支的实际 endpoint 或 branch ID。清理本次测试对象时核对归属。
- 汇报源码 commit 和子模块 commit，或镜像 tag 和可取得的 digest／image ID。附上实际访问入口、配置和日志路径、数据目录、已完成的验收和具体阻塞。凭据仅报文件或 Secret 名称。

## 示例

**输入** 给我一份在 ARM64 Linux 上用已有镜像部署 openGauss 数据分支的方案。

**输出** 使用 Docker 流程，列出镜像标签和架构检查、部署配置、带 `--skip-pull` 的启动命令，以及主、子分支的连接和数据隔离验收步骤。
