# 核对与交付归档

## 内容核对

先写 `release-manifest.json`，包括架构、CANN 基础镜像、参考镜像、产出 tag/ID/label、内核和 SPQ 的输入及最终 SHA、AGE 来源、四个 GV SO 校验值、构建参数与测试范围。`enable_brute_force_threshold` 取本轮 `contrib/gv_index/gv_graph_index_handler.cpp` 的实际值，记录为编译使用的参数，不能当作 SQL GUC。

用所选分支的 `docker/cann/verify-delivery.py`（如有，按其 manifest 要求准备字段），或做同等检查：

- 安装归档与镜像 `/usr/local/opengauss` 的目录、普通文件、权限与链接目标一致，无泄漏构建主机路径的链接。按实际内容比对，不固定文件数量。
- 四个 GV SO 的 SHA-256 同时与原始输入一致。核对 gosu、SCWS 与参考镜像，entrypoint 与去掉密码输出的约定版本一致。镜像 label 的内核/SPQ SHA 与 manifest 一致。
- 分开命名 `*-install.tar.gz` 和 `*-image.tar.gz`。安装归档是数据库安装树，不含整套 CANN 根文件系统；镜像归档用于 `docker load`。

## 导出与回读

先确认 Docker daemon 有足够临时磁盘。示例使用本轮已设置的 `IMAGE_TAG`、`IMAGE_ARCHIVE`、`INSTALL_ARCHIVE` 和 `DELIVERY_DIR`。使用不含原镜像的独立 Docker daemon 或宿主机回读，避免已有标签掩盖失败。用 `LOAD_CONTEXT` 指向该导入环境；若只能在已有镜像的 daemon 回读，应另外检查归档内的标签与镜像 ID，并在报告注明未独立恢复。不要为测试移除共享环境中的原有镜像。

```bash
set -Eeuo pipefail
image_id=$(docker image inspect --format '{{.Id}}' "$IMAGE_TAG")
docker image save "$IMAGE_TAG" | pigz -1 > "$IMAGE_ARCHIVE.tmp"
pigz -t "$IMAGE_ARCHIVE.tmp"
mv -- "$IMAGE_ARCHIVE.tmp" "$IMAGE_ARCHIVE"
tar -tzf "$INSTALL_ARCHIVE" > "$DELIVERY_DIR/logs/install-package-entries.txt"
docker --context "$LOAD_CONTEXT" image load -i "$IMAGE_ARCHIVE" \
  2>&1 | tee "$DELIVERY_DIR/logs/docker-load.log"
loaded_id=$(docker --context "$LOAD_CONTEXT" image inspect --format '{{.Id}}' "$IMAGE_TAG")
test "$image_id" = "$loaded_id"
```

## 报告与校验

- 保存两个归档、`release-manifest.json`、`REPORT.md`、测试与一致性结果、相关构建/回归日志及必要的来源材料。来源材料要足以重建本轮输入，比如 Git bundle、差异、未跟踪的构建附加文件和实际执行的 runner。bundle 不包含未提交的改动，增量 bundle 需记录前置历史。命令与日志去掉密码等敏感信息。
- 报告给出实际 SHA、镜像 ID、取样拓扑和参数、已通过/失败/阻塞/未测项，以及已知问题和适用的临时处理。完成报告后，对要交付的文件生成 `SHA256SUMS`，在交付目录用 `sha256sum --check --quiet SHA256SUMS` 核验。排除清单自身与测试数据目录，生成后变动纳入清单的文件要重新计算。
- 检查原有容器状态，只清理本轮创建的资源，保留需要复核的失败日志。

## 按部署范围验证

- **无 NPU**：导入前核验 SHA-256；用 `--runtime=runc` 启动独立测试容器，只绑定回环端口和新数据卷，传入 `GS_PASSWORD` 或 `GS_PASSWORD_FILE`，不透传 NPU 设备或驱动。确认 SQL 查询和 CPU `vamana` 可用。密码通过环境或受控文件传入，避免记录在可复用命令和日志里。
- **AGE 与 SPQ 同库**：在要安装 AGE、建图或建立标签的会话中先执行 `SET spq.enable_ddl_propagation=off`，本地 DDL 完成后恢复原设置。图留在本节点。Cypher 会话 `LOAD 'age'`，设置包含 `ag_catalog` 的 `search_path`，关闭线程池。若显式事务进入失败状态，先 `ROLLBACK` 再重试。
- **既有 SPQ 2.0.0 数据库**：以对应安装包的 `share/doc/spq/MIGRATION.md` 为准。包含 record helper 的迁移方案要求业务查询静止、CN/DN/物理备机先部署匹配的内核和插件，再由扩展所有者或超级用户对每个 CN/DN 上的 SPQ 数据库执行 `share/postgresql/extension/record-field-names-2.0.0.sql`。该脚本幂等，区别于 `ALTER EXTENSION spq UPDATE`。按部署要求刷新仍加载旧 SO 的后端会话；混合版本或滚动升级应单独验收。
