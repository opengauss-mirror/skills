# 选择源码与三方构建环境

## master 平台与自动选包

| openEuler 系列 | aarch64 文件后缀 | x86_64 文件后缀 | ENABLE_OPENEULER_MAJOR |
|---|---|---|---|
| 20.03（含 SP） | openEuler_arm.tar.gz | openEuler_x86_64.tar.gz | 保持分支默认 |
| 22.03（含 SP） | openEuler_2203_arm.tar.gz | openEuler_2203_x86_64.tar.gz | ON |
| 24.03（含 SP） | openEuler_2403_arm.tar.gz | openEuler_2403_x86_64.tar.gz | ON |

依据为 [master README](https://gitcode.com/opengauss/openGauss-server/blob/master/README.md) 的支持平台与 binarylibs 表。20.03 在 master 行使用不带系统版本数字的命名。只支持 64 位，本工具不做交叉编译。脚本在实际检出的 README 里查找精确匹配的官方 HTTPS 链接，缺项时停止自动选择。

两种架构共用 CMake 配置、编译、安装、初始化及建备流程。BUILD_TUPLE 取 uname -m，CC/CXX 与库路径指向选中的同架构工具链。上游 CMake 会自行选择 CPU 选项，例如 x86_64 使用 SSE4.2、CX16；无需手动把 ARM 的编译参数复制到 x86。OS 版本开关与架构选择独立。ARM 启用 NUMA 时需要系统开发头文件 numa.h，对应 openEuler 的 numactl-devel，仅有 numactl-libs 仍可能报缺头文件。

```bash
# 只读检查，不下载。SOURCE 为自己的 master 源码目录
python3 scripts/binarylibs.py plan --readme "$SOURCE/README.md"
# 固定属于 master 的完整 commit 时，显式给出它的三方包系列
OG_BINARYLIBS_SERIES=master bash scripts/build.sh "$REPOSITORY" "$MASTER_SHA" auto "$NEW_BUILD_ROOT" 8
```

默认缓存位于 ~/.cache/opengauss-build-deploy，可通过 OG_BINARYLIBS_CACHE 指定私有目录。可用的发布方 .sha256 或使用者提供的 OG_BINARYLIBS_SHA256 用于比对；若未取得参考摘要，保留本次下载的 SHA-256 并在记录中标为未对照。HTTP ETag 用于缓存更新判断。离线可设 OG_BINARYLIBS_ARCHIVE 为已下载且保留官方文件名的压缩包，并设置可信 SHA-256，或直接传匹配的已解压目录。源代码也可以来自本地 Git 仓库。

## 构建条件

1. 先取目标分支或完整 SHA，再读取同一 ref 的 README。binarylibs 包须与分支、CPU 架构、发行版和工具链匹配。master 的“latest”下载内容可能变化，实际构建记下下载地址和本地 SHA-256；有官方摘要时先核验。自行构建三方库可从[三方源码](https://gitcode.com/opengauss/openGauss-third_party)按对应分支操作。
2. 安装目标分支 README 列出的基础开发工具，如 Git、GNU make、CMake、Bison、Flex、Perl、Python 开发组件和适用的 JDK。脚本优先选三方包内匹配的 JDK，其次沿用 JAVA_HOME 或发现的 javac。用干净普通用户 shell，给源码、构建对象、安装目录及数据库各留磁盘空间。在 openEuler 24.03 ARM 的实测中，仅源码、对象和安装目录就合计约 10 GiB，另外还需要三方库、数据和构建峰值空间。
   20.03 的精简系统还应确认编译器能找到 numa.h、lapacke.h，链接器能找到 libopenblas.so 和 libedit.so。运行库的版本化文件存在时，仍可能缺开发头或链接器名称。私有依赖目录可用 CPATH 指定头文件，CMAKE_LIBRARY_PATH 供 CMake 查找库，LIBRARY_PATH 供编译器链接，LD_LIBRARY_PATH 供实际程序加载。首选使用与系统相配的正式开发包。
3. 隔离的 CMake 脚本使用目标分支所需的 CC/CXX、THIRD_BIN_PATH、DEBUG_TYPE、PREFIX_HOME，按 openEuler 版本及包内 OpenSSL 配置相应开关。`ENABLE_MULTIPLE_NODES=OFF` 是此处单节点数据库的编译形态，同机主备通过两个这样的进程做复制。
4. 若目标分支说明采用仓内驱动，使用全新源码检出目录，参照其 README 运行 `bash build.sh -m release -3rd "$BINARYLIBS"`；该分支声明支持时可加 `--cmake`。按实际日志取得安装目录（常为 dest），随后直接使用本 skill 的 lab.py。不同发布大版本的 binarylibs、编译器和 GUC 可能不同。
5. 编译失败首先找 build.log 的首条编译/链接错误。工具启动即报 GLIBCXX 版本缺失时，检查系统 CMake 是否误加载三方 GCC 的 libstdc++。gaussdb 或 gsql 启动缺少动态库时，先将 GAUSSHOME/lib 加入当前进程的 LD_LIBRARY_PATH，再用 ldd 检查缺项。避免修改全机动态链接配置。
