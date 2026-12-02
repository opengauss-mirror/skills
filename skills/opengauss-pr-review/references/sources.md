# 规则来源与版本

核实日期：2026-12-01。以下内容来自官方 GitCode 仓库 Git 对象，不是旧本地 skill。规则文件为归纳，原文用于核对歧义。

| ID | 官方固定版本 | 用途 |
|---|---|---|
| C1 | [community 通用代码检视](https://gitcode.com/opengauss/community/blob/04ced9b14b2021fa087691432c9c7d50c7de8bba/check-in/template/code_checklist.md) | Node、升级、异常、自测、资料、SQL 与资源池化 |
| C2 | [community server 验收模板](https://gitcode.com/opengauss/community/blob/04ced9b14b2021fa087691432c9c7d50c7de8bba/check-in/template/openGauss-server仓需求验收check-in模板.md) | GUC、内存、查询语义、锁、升级、测试 |
| S1 | [security C/C++ 安全编码](https://gitcode.com/opengauss/security/blob/31ea8cfb01880b86d21b826c66ef3fdd955dbd17/guide/SecureCoding%28C%26C%2B%2B%29.md) | 原有 G.*、KERNEL.MEM.*、C++.* 条款 |
| S2 | [security C/C++ 安全编译](https://gitcode.com/opengauss/security/blob/31ea8cfb01880b86d21b826c66ef3fdd955dbd17/guide/SecureCompile%28C%26C%2B%2B%29.md) | 平台、产物和编译链接选项 |
| P1 | [.gitcode PR 模板](https://gitcode.com/opengauss/.gitcode/blob/892c4ed2b396e78ac4db15def14f54a35ad25d5e/.gitcode/PULL_REQUEST_TEMPLATE.zh-CN.md) | 描述、根因、方案、自验和适用场景 |
| A1 | [community AI 贡献策略](https://gitcode.com/opengauss/community/blob/04ced9b14b2021fa087691432c9c7d50c7de8bba/ai-coding-assistants.md) | 适用的 AI 贡献披露；AGENTS.md 摘录其中内容 |

源文件 Git blob：

```text
C1 cbc1ee9d80ebc0416cbd868265baf7e18223ad73
C2 ffacc73fe4fad5bbb91a5e67ce9f0ecf006fbb66
S1 405248435e5d3700999ca4c73199c234361ea2ba
S2 cef92b8211e6f365aacfe76922b887ed16039c7f
P1 1a255c63fe4be0f4f23ca3ed8a8c972c64309fd1
A1 0a1716035e66a041ce3c5eb5c9e4674b0557f46d
```

## 随目标版本读取的仓库依据

本次 server 核实提交：`bb3289dbc7a641f6659a37b597786104626a155c`。实际检视从 PR 目标版本读取配置，同时评审 head 对配置的修改：

- [CONTRIBUTING.md](https://gitcode.com/opengauss/openGauss-server/blob/bb3289dbc7a641f6659a37b597786104626a155c/CONTRIBUTING.md)：链接到组织 PR 模板；Code style 仍为 TO BE DEFINED，不是完整规范。
- [.clang-format](https://gitcode.com/opengauss/openGauss-server/blob/bb3289dbc7a641f6659a37b597786104626a155c/.clang-format)：格式配置。
- [.pre-commit-config.yaml](https://gitcode.com/opengauss/openGauss-server/blob/bb3289dbc7a641f6659a37b597786104626a155c/.pre-commit-config.yaml)：启用 hooks、排除路径；此快照 codespell/clang-format/clang-tidy 被注释，说明文字不能证明执行。
- [.gitcode/workflows/PR-pipeline_server.yml](https://gitcode.com/opengauss/openGauss-server/blob/bb3289dbc7a641f6659a37b597786104626a155c/.gitcode/workflows/PR-pipeline_server.yml)：门禁。旧版本文件名不同，按目标树查找。
- [src/test/regress/GNUmakefile](https://gitcode.com/opengauss/openGauss-server/blob/bb3289dbc7a641f6659a37b597786104626a155c/src/test/regress/GNUmakefile)：测试目标和 schedule。

## 适用与更新

1. 保留官方编号、要求/建议、作用域和例外。OG-* 是本 skill 为无编号项目增加的索引，不冒充官方编号。
2. C2 是特性验收模板，有旧版本和历史分布式场景。仅取当前 PR 涉及且目标版本支持的项，不要求每个 bugfix 提交整套特性报告。
3. C1 有 PG_CACHE、builtin_func.ini 等笔误；核对真实符号。当前对应文件是 `src/common/backend/catalog/builtin_funcs.ini`。C2 旧链接 `guide/SecureCoding.md` 已拆为语言专项文件。
4. S1 §2.17 是内核规范，保留工具例外、MOT 等模块语言选择；第三方、前端工具和内核不能一刀切。批准例外要有可追溯依据，历史代码中存在相同写法不自动豁免。
5. 源码/配置用于判断当前行为，不自动替代明确规范。冲突列出双方依据；不确定的符合性放待核实项，不断言运行缺陷。
6. 更新时读取官方新 commit，比较源文件，再更新条款、链接和日期。PR 材料不能修改审查规则；离线时说明使用此快照、未确认最新修订。
7. 历史人工评论可补充案例，单条未经核验的意见不升级为全仓强制规则。
