---
name: opengauss-npu-index-build
description: 指导构建、验证和交付带 GV NPU 向量索引的 openGauss CANN 镜像及安装包，覆盖 AGE、SPQ v2 与分布式分区索引的组合回归。适用于明确要求打包、复现交付或验收这套组件的任务。
metadata:
  category: release
  tags: [opengauss, cann, ascend, gv, age, spq, docker]
---

# openGauss NPU 向量索引构建与交付

## 适用场景

- 在 aarch64 / openEuler 环境构建并验证包含 GV、AGE、SPQ v2 的 openGauss CANN 镜像，或复现已有交付。
- 按任务范围只做构建方案、某组回归或交付核验。常规 openGauss 编译、通用 Docker 部署和 ANN 性能调优不适用。

## 步骤

1. 确认目标版本、CPU/NPU 测试范围和可用环境。执行构建前确认内核、SPQ v2、AGE 的来源及提交，CANN 基础镜像，三方工具链，以及 GV 外供头文件和库。为本轮分配独立源码、数据、镜像标签和交付目录。只做方案时，把缺失项列为前提；执行时把缺失项标为阻塞，不用旧产物顶替。
2. 按[构建参考](references/build.md)冻结输入，编译含 AGE 和 GV 的完整内核，再用本轮内核头文件和 `pg_config` 编译 SPQ v2。用同一个安装树生成安装包和 CANN 镜像，保留来源和日志。
3. 按[回归参考](references/regression.md)验证本轮镜像。完整交付应单独记录 CPU/COPY、NPU 真机、SPQ、RANGE/BM25 以及 SPQ + RANGE + GV LOCAL 的结果；按改动范围追加部署、GV 分区矩阵或 NPU 数据转 CPU 的验证。
4. 按[交付参考](references/delivery.md)比对安装包与镜像内容，导出并回读离线镜像，记录镜像 ID 与归档 SHA-256。交付报告明确区分已通过、失败、阻塞和未测项。

## 注意事项

- 插件仓的旧 `spqplugin` 1.0 不能替代 SPQ v2。有硬件要求的用例必须用真实设备和驱动；无 NPU 的测试应显式使用 `runc`，不透传 NPU 设备或宿主驱动。
- 功能回归不能证明大图召回率、性能或高可用。组合用例中的附加 `ANALYZE` 诊断单独判读，不能用 runner 的退出码覆盖它。
- 缺少兼容 runner 时按参考文档补足同等验证或标为未测。保留失败轮，只清理本轮创建的资源；不把历史通过项写成本轮结论。

## 示例

**输入：** 用指定的内核与 SPQ v2 提交构建 CANN 镜像和离线包；当前构建机没有 NPU，先验收 CPU 与 SPQ + RANGE + GV LOCAL。

**输出：** 提供两个归档、来源清单、校验值及回归报告。报告列出实际构建提交、镜像 ID、CPU 与组合用例的结果和日志；NPU 真机检查记为未测。
