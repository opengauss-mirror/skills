# 回归矩阵与证据

按本轮功能和发布范围选用下列测试，逐项记录通过、失败、阻塞或未测。确认 runner 来自本轮冻结的源码或已记录来源的测试包；先核对参数、运行环境和镜像 ID。`docker/cann/` 下的脚本名是分支示例；缺失时根据通过标准补用例或标为未测。每次执行用独立数据和日志目录，重试时保留失败轮。组合测试和 GV 分区矩阵需要可用的 psycopg3 环境。

## 基础功能

| 范围 | runner 示例 | 通过标准 |
| --- | --- | --- |
| CPU、AGE、GV、COPY | `test-image-copyfix.py --mode cpu` | 使用 `runc`，无 NPU 设备、宿主驱动挂载或特权模式；检查依赖无 `not found`、TCP 密码认证、事务、AGE 增删改查与升级、GV 的 ASTORE 和 USTORE（RCR/PCR）索引，以及动态写入、REINDEX、回滚和重启。COPY 涵盖并发写入的 LIST、RANGE 和两种存储引擎；做双向 `EXCEPT ALL` 比较 ID、分区键及完整 payload，并验证失败回滚。 |
| NPU | `test-image.py --mode npu --device "$NPU_DEVICE"` | 在实际硬件上检查 ACL 初始化、可见设备数和设备内存往返；确认 ASTORE 和 USTORE 实际走 NPU 建图，覆盖未 ANALYZE、NULL 和空表，并在重启后核对查询。真实驱动库应在 CANN `devlib` stub 之前解析。按实际透传设备映射设置 `npu_device_mask`，单卡透传时容器内逻辑编号通常为 0。 |
| SPQ 和 COALESCE | `test-spq.py` | 可用 1 CN + 1 DN、两 shard 的 CPU 拓扑，验证节点注册、DML、回滚、聚合与过滤、COALESCE、AGE 共存，以及分布化前后建 GV 索引和查询。保留 CN 的 Adaptive 计划及 DN 实际索引扫描证据。 |
| 分布式 RANGE 和 BM25 LOCAL | `test-range-bm25.py` | 用 1 CN + 2 DN 检查分区 DDL 边界、分布化、COPY、失败回滚和重试、UPSERT、分区选择、跨会话 ADD 边界、拒绝的转换和重命名，以及 INSERT SELECT / CTAS。原生 BM25 结果与本轮分支 expected 规范化后应一致。分布式 BM25 在全局 IDF 开启和关闭时，分别比较裁剪与不裁剪的 ID 和评分；全局 IDF 用全表统计，两个 DN 的实际扫描应显示裁剪后迭代分区数下降。也要验证重启。 |

无 NPU 测试即使在 Ascend 宿主机上也显式使用 `runc`。有 NPU 测试按宿主机配置传入计算设备、管理设备和真实驱动，记录容器内逻辑设备；`num_parallels` 是建图 worker，不能据此推断客户端并发或 NPU 利用率。多节点测试选择实际可用的网络；若 runner 使用 host 网络，限制为回环地址和独立端口，trust 认证只用于隔离测试集群。

SPQ 测试在所有 CN/DN 配置 `shared_preload_libraries='spq'` 后重启。历史兼容基线使用 A 兼容数据库、关闭线程池、`enable_pbe_optimization=off` 和 `password_encryption_type=1`；按所选版本核对。各节点创建 `spq`，需要向量索引的数据库也创建 `gv_index`。CN 通过 `spq_set_coordinator_host`、`spq_add_node` 登记拓扑。

若所用分支提供相同参数，CPU runner 示例（`TEST_ROOT` 为本轮独立数据和日志根目录）：

```bash
set -o pipefail
mkdir -p "$TEST_ROOT"
python3 "$CORE/docker/cann/test-image-copyfix.py" "$IMAGE_TAG" \
  --mode cpu --work-dir "$TEST_ROOT/data-cpu" --logs "$TEST_ROOT/logs-cpu" \
  2>&1 | tee "$TEST_ROOT/cpu-runner.log"
```

## SPQ + RANGE + GV LOCAL 组合验收

单项回归不能替代组合验收。使用 1 CN + 2 DN、按 ID HASH 分布的两 shard，每 shard 多个 RANGE 分区。覆盖 ASTORE / USTORE 和 L2 / cosine，可用 L2 验证先分布化后建索引、cosine 验证已有数据和索引后再分布化。runner 把待测 ID 当作参数，或在本轮执行副本更新旧 ID 断言；保留身份检查。

- CN TopK 的 ID 顺序和距离须与本地无索引参考表的精确扫描一致。使用确定的排序方式，避免并列距离干扰结果比较。
- 记录 CN 实际 `Spq extensible Adaptive` 计划，在两个 DN 用 `EXPLAIN ANALYZE` 核对实际 `Partitioned Index Scan`。检查 LOCAL 子索引可用，裁剪查询在每个 DN 仅迭代命中的分区。CN 不支持的 `EXPLAIN ANALYZE` 不能替代 DN 证据。
- 覆盖插入、跨分区更新向量与分区键、删除、回滚、重启；DML 后比较与参考表的全部数据，不能只比 TopK。
- 若为确认 CPU `vamana` 索引路径而关闭顺序和 bitmap 扫描、调高 `gv_graph_nprobes`，在报告记录设置，参考查询则独立启用顺序扫描。这只能证明该计划下的功能行为；代码中的 `enable_brute_force_threshold` 也可能让小数据走精确检索，需另行验证默认计划、大图 ANN 召回率或 NPU 表现。
- 把分布式 `ANALYZE` 单独验收，包括 `public` 和自定义 schema 对照。检查结构化结果中各 case 的 `analyze` 字段，runner 退出 0 不能替代这一检查。历史 CN 在自定义 schema 中的 `ANALYZE cannot run inside a transaction block` 也影响普通分布式表；以本轮结果更新结论。如果仍复现，用 `pg_dist_shard`、`pg_dist_shard_placement` 和 `pg_catalog.shard_name` 确认物理 shard 和实际 DN，再按权限在对应 DN 独立执行 `ANALYZE`；单独记录这是临时处理。

## 按发布范围追加

- 部署：若提供 `test-deployment.py`，分别用 env 和 file 模式核对密码，验证端口、额外 GUC、初始化 SQL、source/可执行 shell、gzip/xz、忽略 txt 及数据目录复用。健康检查需要 PID 1 已进入正式 `gaussdb` 且 SQL 可用。连接数预期按目标镜像配置核对，不照抄参考镜像。
- GV 原生分区：若提供 `test-gv-partitions.py`，在 CPU 和 NPU 各跑 ASTORE / USTORE、L2 / cosine、普通表 / 分区表和不同 worker 数，覆盖 DML、REINDEX、参数查询、关联 rescan 和重启。按本机设备调整执行副本并记录，runner 的固定示例设备不代表本机。
- NPU 构建后转 CPU：保留含已建成索引的测试数据；先确认原 NPU 容器已停止，再用 `test-npu-to-cpu.py` 或等价 runner 从同一数据目录启动无 NPU 设备和驱动的新容器，核对查询。若 runner 需要原容器身份，等转测结束再按结果文件中的确切容器名清理。离线场景可用 `test-offline.py` 或等价 runner，确认新容器以 `--network=none` 启动；必须使用已生成的 NPU fixture。

## 失败判读

- `gsql -At` 可能隐藏 COPY 命令标签；用退出状态、数据比较和回滚判定。比较回归 expected 时，用容器内合并后的输出避免 Docker 复用 stdout/stderr 改变诊断顺序。NOTICE 计数只匹配实际消息行，排除 DEBUG 中引用的源码文本。若确认 fixture 的历史预期已过时，例如 DN 的 CHECK violation 应保留 SQLSTATE `23514`，只调整执行副本，并记录差异和原因。
- 按本轮分支说明确认未开放的分布式分区操作和 BM25 全局统计边界。历史支持基线为一级 RANGE、HASH 分布、单 placement；分布式分区 REINDEX、其他分区类型和部分维护操作不在该基线内。全局 IDF 默认状态和 fallback 入口按实际版本核对。普通 COALESCE 用例通过也不代表支持 SPQ 在分布式 UPDATE 中执行 `now()` 等非 `IMMUTABLE` 函数。
- 报告写明镜像 ID、设备与拓扑、runner 来源、实际参数、日志及结构化结果、通过标准、已知问题，以及未覆盖的性能、长稳、崩溃恢复、高可用和大规模 NPU 建图等范围。不同版本或不同镜像的结果分开记录。
