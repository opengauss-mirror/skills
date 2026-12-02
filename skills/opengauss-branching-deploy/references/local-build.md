# 本地源码编译

## 仓库文档

读取 Neon 仓库的 `BUILD_RELEASE.md`（Release 构建及产物）、`README.md` 的 Linux 依赖段，以及 `test_runner/regress_og/README.md`（openGauss 环境变量和回归测试）。以目标分支的 `Makefile`、`opengauss.mk`、`rust-toolchain.toml` 和 `test_runner/regress_og/sql/neon_env_setup.sh` 核对参数。需要两节点部署时，另查 `deployment/deploy_2node/README.md`。[Neon 官方编译指南](https://gitcode.com/opengauss/neon/blob/neon_release_9129/BUILD_RELEASE.md)

## 构建

使用路径不含空格的 Linux checkout。全新环境可检出官方分支及其子模块。

```bash
git clone --branch neon_release_9129 --recurse-submodules https://gitcode.com/opengauss/neon.git
cd neon
```

1. 按仓库文档准备 C/C++ 工具链、Git、GNU Make、CMake、flex/bison、clang/libclang、OpenSSL、protoc 和仓库指定的 Rust 工具链。读取 `vendor/openGauss/README.md` 的编译环境段，准备与目标架构、发行版和所选 openGauss 源码相匹配的 binarylibs。
2. 确认 `vendor/openGauss/build.sh` 存在。用 `git ls-tree HEAD vendor/openGauss` 和 `git -C vendor/openGauss rev-parse HEAD` 核对 gitlink 与实际子模块 commit。全新 checkout 如未初始化子模块，执行 `git submodule update --init --recursive`。已有修改时，先核对用户选择的源码基线。
3. 在 Neon 仓库根目录，以 Release 构建。并行度按内存调整。构建目标通过 `opengauss.mk` 启用 `ENABLE_NEON=ON`，并安装 openGauss 与 Neon 扩展。

```bash
export OPENGAUSS_BINARYLIBS_DIR=/absolute/path/to/binarylibs
test -d "$OPENGAUSS_BINARYLIBS_DIR"
BUILD_TYPE=release make -j"$(nproc)"
```

依当前默认安装路径检查 `target/release/neon_local`、`pageserver`、`safekeeper`，以及 `og_install/V702/bin/{gaussdb,gsql}` 和 `og_install/V702/lib/postgresql/neon.so`。如果改过 `OPENGAUSS_INSTALL_DIR`，以下运行路径也要随之调整。动态库找不到时，先检查 binarylibs 版本和 `ldd` 输出。

## 初始化、启动和验证

从构建目录运行，示例使用父目录已存在的专用绝对路径和空闲端口。用 `ss -lnt` 核对默认存储服务端口以及 endpoint 的 SQL、外部 HTTP 和内部 HTTP 端口。`neon_release_9129` 省略 HTTP 参数时使用 SQL 端口偏移 2 和 3。自定义 `NEON_REPO_DIR` 时，直接从所选 profile 的二进制执行 `init`，它会写入对应的 `neon_distrib_dir`。仓库的 `make configure-release` 修改固定的 `.neon/config`。

```bash
export OPENGAUSS_DISTRIB_DIR="$PWD/og_install"
export GAUSSHOME="$OPENGAUSS_DISTRIB_DIR/V702"
export LD_LIBRARY_PATH="$GAUSSHOME/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export NEON_REPO_DIR=/absolute/path/to/new-branching-state
NEON_LOCAL="$PWD/target/release/neon_local"

"$NEON_LOCAL" init
grep -E '^(pg_distrib_dir|neon_distrib_dir) ?=' "$NEON_REPO_DIR/config"
"$NEON_LOCAL" start
"$NEON_LOCAL" tenant create --pg-version 14 --set-default
"$NEON_LOCAL" endpoint create main --branch-name main --pg-version 14 --pg-port 55432
"$NEON_LOCAL" endpoint start main
"$NEON_LOCAL" endpoint list
"$GAUSSHOME/bin/gsql" -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -p 55432 -U cloud_admin -d postgres -c 'SELECT 1;'
```

`neon_release_9129` 中 `neon_local` 的 `--pg-version 14` 映射到 openGauss 的 `V702`。端口和角色以实际 endpoint 为准。执行主分支测试写入后，按需创建子分支。

```bash
"$NEON_LOCAL" timeline branch --branch-name feature --ancestor-branch-name main
"$NEON_LOCAL" endpoint create feature --branch-name feature --pg-version 14 --pg-port 55436
"$NEON_LOCAL" endpoint start feature
"$NEON_LOCAL" timeline list
"$NEON_LOCAL" endpoint list
"$GAUSSHOME/bin/gsql" -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -p 55436 -U cloud_admin -d postgres -c 'SELECT 1;'
```

需要跑仓库回归时，先读 `test_runner/regress_og/README.md`，在隔离环境的 `test_runner/regress_og` 下执行 `make check-branch-inherit`，并核对测试脚本所用端口及数据目录。失败时检查 `$NEON_REPO_DIR/config`、`$NEON_REPO_DIR/endpoints/<endpoint>/compute.log` 和存储组件日志。停止时使用相同的 `NEON_REPO_DIR` 和 `neon_local stop` 保留数据。已有实例重启使用 `start`，随后用 `endpoint list` 检查并按需启动对应 endpoint。
