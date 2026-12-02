# 按变更触发的专项

来源见 [sources.md](sources.md)，路径按目标版本确认。

| 触发 | 定位线索 | 小节 |
|---|---|---|
| Node 字段/表示 | include/nodes、common/backend/nodes | Node |
| 系统对象/持久化格式/版本判断 | catalog、upgrade_sql、globals.cpp、WAL/redo | 系统对象与升级 |
| GUC 注册/默认值/校验 | utils/misc/guc*、gs_guc、sample | GUC |
| SQL 解析/重写/函数 | parser、optimizer、utils/adt、pg_dump、replication | SQL 与优化器 |
| 执行/共享状态、锁 | executor、vecexecutor、opfusion、lmgr、stream/threadpool | 执行器与并发 |
| DDES/DMS/DSS | ddes、storage/dss 及调用者 | 资源池化 |
| 编译/链接/依赖 | CMakeLists.txt、cmake、configure、Makefile | 构建 |

## Node

**OG-NODE-01 / C1：配套实现与兼容。** 修改 Node 字段时找出实际存在的 `_copyXXX`、`_equalXXX`、`_readXXX`、`_outXXX`，核对复制、比较、读写和初始化。某类型没有某接口时不要求凭空补齐；解释遗漏如何影响调用者。

涉及 `_outXXX` 修改时按 C1 核对升级版本控制；对应 `_readXXX` 核对 IF_EXIST 等兼容机制和缺省字段。`_copy/_equal` 不机械要求版本门控。采用其他框架时确认等效机制及项目依据。

初始定位 `src/common/backend/nodes/{copyfuncs,equalfuncs,readfuncs,outfuncs}.cpp`。

## 系统对象与升级

**OG-CAT-01 / C1：系统对象一致性。** 新增系统表、索引、函数、视图、类型或转换规则，核对升级 SQL 与 OID 分配。相关创建按原文使用 `SET LOCAL inplace_upgrade_next_system_object_oids`。函数对比 `builtin_funcs.ini` 和升级 SQL 的 strict/volatility、procost、prorows 等属性，避免 initdb 与升级结果不同。

**OG-UPG-01 / C2「升级/前向兼容性」。** 系统表变更核对升级、回滚和版本；WAL 等持久化及执行态格式变化，检查混合版本读写、失败回退。不是每个 WAL 修复都需要新格式或版本，先确定契约是否变化。

检查目标的 `GRAND_VERSION_NUM`、feature gate、`src/include/catalog/upgrade_sql/` 布局；不固定技能制作时的版本号。按对象适用的 maindb/otherdb、兼容模式与执行顺序核对，不靠文件数量推断。

验证升级、回滚、再升级、升级提交；起始版本取当前支持矩阵，C2 的旧版本示例不自动成为当前必测列表。

## GUC

**OG-GUC-01 / C2「新增GUC参数适配项」。** 核对类型、范围、生效级别、check/assign 和默认值。需要进入配置样例的检查目标 sample；允许 gs_guc 设置的检查 `src/bin/gs_guc/cluster_guc.conf`。这两项有条件，不对全部内部参数一律要求。

**OG-GUC-02 / C2「GUC参数/前向兼容性」。** 新增、删除及默认值/范围/单位/生效行为变更，核对评审依据、升级自验、OM 安装升级影响。旧配置能否启动、reload 失败后是否一致需要代码证据；评审材料缺失放规范/验证项，不直接判运行缺陷。

## SQL 与优化器

**OG-SQL-01 / C1「内核SQL兼容性」及 C2「查询解析」。** 新语法/函数检查导入导出、逻辑复制。新关键字核对 kwlist 与语法类别及旧对象名；新增 DML 核对缺失列和默认值。

**OG-OPT-01 / C2「查询重写」。** 推导 NULL、空集、外连接、Semi/Anti/Full Join 的语义，核对测试。子查询提升或 Var 搜索追踪 sublink、varlevelsup、varno、join alias；不能从函数名字推断遍历覆盖。

**OG-SQL-02 / C2「系统函数/NULL值处理」「兼容性设计原则」。** 非 strict 函数处理 NULL 入参；区分兼容冲突/非冲突项，核对适用 gate 和其他模式回归。模式名称取目标版本。

**OG-CACHE-01 / C1 和 C2「Regular Lock」。** 系统表访问核对适用 syscache/索引；获取 tuple 到使用间的并发修改窗口核对锁与有效性保证。使用 cache 不自动等于并发安全。

## 执行器与并发

**OG-CONC-01 / C2「临界区访问」「锁」「鲲鹏平台乱序」。** 列出共享状态读写者、锁/原子协议、发布读取顺序及生命周期；volatile 不替代同步。核对 SpinLock/LWLock 配对、持有区间和锁序；常规锁结合事务/资源管理语义，不要求所有路径立即释放。

**OG-ERR-02 / C2「事务回滚/错误清理」。** abort/回滚修改关注复杂操作、分配及锁获取导致的二次失败；给具体路径。

以下是**本 skill 的调查方法，非额外官方禁令**：语义相同时，对照普通/向量化执行器/opfusion、astore/ustore、相关 redo。先证明共享被修改的不变量，再检查遗漏；不要求所有引擎随每个改动一起修改。

## 资源池化

**OG-SS-01 / C1「资源池化」。** DDES 推点修改需核对相应 SS_TEST 证据；映射到目标版本真实 SS/HA 门禁，不只查标签。开关、错误级别、切换恢复按调用链分析；普通 fastcheck 不等于资源池化验证。

## 构建

**OG-BUILD-01 / S2。** 安全编译/链接变化区分可执行文件、动态库、架构和构建类型，核对 PIC/PIE、栈保护、RELRO、不可执行栈等有效参数。保留平台条件与例外，不对调试产物机械要求 strip，不在评审中改宿主 ASLR 设置。

**派生检查**：新增源文件/库/开关核对实际支持的构建打包路径；Make/CMake 同步需考虑自动源文件发现和条件编译，不要求两个文件必须同时出现在 diff。
