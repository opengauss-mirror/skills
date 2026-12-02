# 构建 openGauss CANN 镜像与安装包

## 冻结源码与外供库

| 输入 | 本轮必须确认的内容 |
| --- | --- |
| openGauss 内核 | 官方基线、需要集成的功能提交、最终构建提交，以及目标范围要求的修复（如分区 COPY 修复）是否已包含。更新时从已交付的集成基线分支出发，按 SHA 合入所需更新，避免漏掉尚未上游的功能。 |
| SPQ | 固定专用 SPQ v2 仓的基线、功能提交和实际构建提交，扩展名为 `spq`。Plugin 仓的 `contrib/spq_plugin` 是旧版，不能混用。 |
| AGE | 固定 Plugin 仓提供 `contrib/age` 的提交，记录来源。随内核编译，确保 `contrib/CMakeLists.txt` 纳入 AGE，并安装 control、版本 SQL 和升级脚本。 |
| GV | 使用批准的外供头文件与 `libannlite.so`、`libascend_kernels.so`、`lib_ascend_ai_core_a.so`、`lib_ascend_vector_core_v.so`。构建前分别计算 SHA-256，打包后按原始字节核验。 |
| 基础层 | 记录 CANN 基础镜像的 tag 和 digest（或本地镜像 ID），以及提供 gosu、SCWS 和基础 entrypoint 的参考镜像身份。 |

复现已有交付时，分别在内核和 SPQ 的新克隆中补齐增量 bundle 的前置历史，运行 `git bundle verify <bundle>` 和 `git bundle list-heads <bundle>`。用 `git fetch <bundle> <bundle中的ref>:<新本地ref>` 导入清单指定的 ref，在该 ref 上创建独立构建分支并比对 `git rev-parse HEAD` 与清单 SHA。确认匹配后再恢复本轮所需的归档补丁、AGE、构建和测试文件；按清单复核解包范围。`git diff --binary HEAD` 可留存已跟踪文件的工作区差异，未跟踪的必要文件需另行归档。切换版本时同步更新 runner 所读的来源字段及镜像 label，以实际 SHA 为准。

## 构建前检查

- 确认目标 aarch64/openEuler、Docker、编译工具、三方二进制依赖、Python 与压缩工具可用。组合及分区 runner 如用 psycopg3，先检查对应 Python 环境。
- 分别考虑编译工具链与容器运行库。CANN 9.2 / openEuler 24.03 的一套已知组合为 GCC 10.3 编译、系统 GCC 12 的 `libstdc++` 提供 GV 所需的 `GLIBCXX_3.4.29`。以本轮外供库的动态链接要求为准。
- 为源码、编译临时文件、构建上下文、镜像、测试数据和导出分别留足空间；shell 的 `TMPDIR` 不会改变 Docker daemon 的临时目录。测试前记录容器状态；根据 runner 核对桥接端口或隔离回环网络。仅隔离且不对外监听的临时测试集群可用 trust 认证。

## 编译顺序与产物

以下命令是兼容分支的示例。`CORE`、`SPQ_SOURCE`、`VECTOR_ROOT`、`THIRD_PARTY`、`WORK_ROOT`、`DELIVERY_DIR`、`INSTALL_ARCHIVE`、`IMAGE_TAG` 指向本轮已确认的输入和输出；先查看所选提交或交付归档的脚本用法和参数，不能假设 `docker/cann/` 在任意分支都有这些脚本。各段在同一 Bash 会话运行，保留日志并检查退出状态。

```bash
set -Eeuo pipefail
cd "$CORE"
mkdir -p "$WORK_ROOT/tmp" "$DELIVERY_DIR/logs"
env VECTOR_HOME="$VECTOR_ROOT" LD_LIBRARY_PATH=/usr/lib64 TMPDIR="$WORK_ROOT/tmp" \
  bash build.sh -3rd "$THIRD_PARTY" --cmake 2>&1 | tee "$DELIVERY_DIR/logs/core-build.log"

test -s mppdb_temp_install/lib/postgresql/libgv_index.so
test -s mppdb_temp_install/lib/postgresql/age.so
test -s mppdb_temp_install/share/postgresql/extension/age.control
```

编译完整单机内核；CN/DN 能力来自 SPQ 插件。确认 AGE 版本 SQL 随安装；缺 `VECTOR_HOME` 时 CMake 可能跳过 GV，内核编译成功不能证明 GV 已打包。再用本轮安装树的 `pg_config` 和头文件编译 SPQ v2，按分支确认 fmgr 兼容实现，已有等效实现时不重复打补丁。

```bash
env TMPDIR="$WORK_ROOT/tmp" bash docker/cann/build-spq.sh \
  "$SPQ_SOURCE" "$CORE/mppdb_temp_install" "$THIRD_PARTY" \
  2>&1 | tee "$DELIVERY_DIR/logs/spq-build.log"
```

核对 `spq.so`、`spq.control`、对应版本 SQL（如 `spq--2.0.0.sql`）、迁移 SQL、`spq_backup`、文档和来源清单。`spq_backup` 的动态依赖、版本和帮助可用，与完整备份还原分别记录。

## 生成同源归档与镜像

```bash
env TMPDIR="$WORK_ROOT/tmp" CANN_INSTALL_PACKAGE="$INSTALL_ARCHIVE" \
  bash docker/cann/build-image.sh mppdb_temp_install "$IMAGE_TAG" \
  2>&1 | tee "$DELIVERY_DIR/logs/image-build.log"
```

- 让便携安装归档与镜像 `/usr/local/opengauss` 共用一个暂存安装树。处理指向构建主机的外部文件链接，保留可用的包内链接。只对本轮编译的产物按需去除调试信息，四个外供 GV SO 留原始字节。若系统 C++ 运行库满足依赖，防止旧 `libstdc++` 混入安装树而抢占加载。
- 从参考镜像引入约定的 gosu、SCWS 和 entrypoint，保留目标镜像的 CANN 环境、设备权限与健康检查。确保 entrypoint 不输出含密码的 SQL，健康检查只在正式 `gaussdb` 已作为 PID 1 且 SQL 已可用时报告 healthy。验收兼容的密码传入、初始化目录和数据卷接口。
- 若软件源不可用，只在确认来源时复用固定的 CANN 系统依赖层，核对它确实源自指定 CANN RootFS，未包含旧数据库安装树。数据库内核及扩展仍使用本轮产物；不能拿旧业务镜像代替构建依赖层。
