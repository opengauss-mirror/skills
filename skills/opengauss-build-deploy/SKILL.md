---
name: opengauss-build-deploy
description: 从指定 Git 分支或提交编译 openGauss-server，在一台 Linux 测试机上部署单实例或同机一主一备；支持复用已有安装目录、验收实际运行版本和 WAL 复制，以及按数据目录启停实验实例。用于原生内核开发和功能验证。跨机生产 HA、OM/CM 集群编排和故障切换需采用相应安装方案。
metadata:
  category: release
  tags: [opengauss, build, deployment, replication, linux]
---

# openGauss 源码编译与同机部署

先确定目标源码 ref、测试机架构、binarylibs 和拓扑。用户说“单机”时默认一个实例；说“一台机器部署主备”时创建两个 gaussdb 进程，各自持有数据目录和 SQL/复制端口，共享同一套编译产物。两者均为单节点内核构建。主备模式下写入主库，备库提供热备只读查询，采用异步 WAL 流复制。同一宿主机故障会同时影响两个实例。

以下命令从解压后的 skill 目录执行。需要普通 Linux 用户、Bash、Git、CMake（脚本使用 --install）、make、Python 3.7+ 和目标分支 README 列出的系统依赖。使用 auto 在线下载还需要 curl、可验证 HTTPS 的 CA 及网络。仅部署现有安装时，需要 Python 和目标版本完整的 GAUSSHOME。

## 1. 编译

对 master，可自动读取当前构建用户态的 /etc/os-release 和 CPU 架构，在刚检出的 README 的 master/gcc10.3 行选取官方包。覆盖 openEuler 20.03、22.03、24.03，各有 aarch64 与 x86_64 两种匹配。脚本验证编译器目标、记录下载信息及 SHA-256，复用匹配缓存。当前工作目录可以在容器里，识别的是实际执行构建的环境。[官方构建说明](https://gitcode.com/opengauss/openGauss-server/blob/master/README.md)

```bash
# 新构建目录由脚本创建。auto 会按平台选包、下载及解压。
BUILD="$HOME/og-build"
bash scripts/build.sh https://gitcode.com/opengauss/openGauss-server.git master auto "$BUILD" 8
export GAUSSHOME="$BUILD/install"
```

现成的三方目录可直接替换 auto。已有官方压缩包的离线用法、固定 master SHA 及只查看选包结果见[构建差异与排错](references/build.md)。维护分支按该分支 README 明确提供三方目录。CMake release 默认 8 个任务；同布局的其他工具链可用 OG_GCC_DIR 指定。输出 build.log、source-commit.txt、build-info.txt、binaries.sha256，auto 另存 binarylibs.json。已编译好时直接把 GAUSSHOME 指向安装目录。

## 2. 选择部署方式

为每套拓扑选择一个新的私有根目录。首次 init 提示输入数据库初始口令，自动化可通过环境变量 OG_DB_PASSWORD 提供。省略端口或填 `auto` 时，脚本自动寻找整段可用的 TCP/UDP 端口。单机或主库优先 15432，备库优先 15452。用户明确要求固定端口时，传数字，冲突会显示冲突的协议和端口，或提示主备端口段重叠。

```bash
# 模式一：单机单实例
python3 scripts/lab.py init --mode single --install "$GAUSSHOME" --root "$HOME/og-one"

# 模式二：同一台机器一主一备
python3 scripts/lab.py init --mode primary-standby --install "$GAUSSHOME" --root "$HOME/og-pair"
```

主库必须固定、备库可以自选时，加 `--port 16432 --standby-port auto`。init 成功后服务保持运行。输出 JSON 和根目录 lab.json 记录实际 SQL 端口。重复 init 会拒绝已有目录。两种拓扑可以使用不同根目录同时保留。

## 3. 登录与验收

```bash
export PATH="$GAUSSHOME/bin:$PATH"
export LD_LIBRARY_PATH="$GAUSSHOME/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
# 示例为同机主备，以部署时的普通 OS 用户通过私有 Unix socket 登录
LAB="$HOME/og-pair"
PRIMARY=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["port"])' "$LAB/lab.json")
STANDBY=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["standby_port"])' "$LAB/lab.json")
gsql -X -h "$LAB/socket" -p "$PRIMARY" -d postgres
gsql -X -h "$LAB/socket" -p "$STANDBY" -d postgres
```

在两个会话分别执行 `SELECT version(), pg_is_in_recovery();`。主库应为 f，备库应为 t。单机取 og-one/lab.json 的 port 和 og-one/socket。

```bash
python3 scripts/lab.py status --root "$HOME/og-pair"
python3 scripts/lab.py verify --root "$HOME/og-pair"
python3 scripts/lab.py stop   --root "$HOME/og-pair"
python3 scripts/lab.py start  --root "$HOME/og-pair"
```

status 报进程、目录、角色和运行版本。verify 有少量真实写入：创建独立探针表、在主库提交随机值、轮询备库读回、查询 streaming 状态、检查备库拒绝写入，最后清理探针；单机模式执行本地写入读回。主备启动顺序是主→备，停止顺序是备→主。停止后数据和日志保留。[目录、端口与恢复方法](references/topology.md)

**输入示例**：“编译这个 commit，在测试机的一个目录下部署同机主备，保留运行。”
**交付示例**：“构建 SHA、binarylibs 与安装目录已记录。主 SQL 端口 16432，备 16452；两端运行版本相同，主 f、备 t；发送端 Streaming，主上新提交的值已在备端读回，备库写入被拒绝。” 使用本轮实际数值和日志填写。
