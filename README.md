# skills

面向openGauss社区的 Agent Skills 合集，覆盖设计、开发、测试等研发环节。

## 目录结构

```
skills/
├── skills/                  # 所有 skill 平铺，一个 skill 一个目录
│   └── <skill-name>/
│       ├── SKILL.md         # 必须
│       ├── scripts/         # 可选：可执行脚本
│       └── references/      # 可选：参考文档
├── template/
│   └── SKILL.md             # 新 skill 模板
├── README.md
├── CONTRIBUTING.md
└── LICENSE
```

## Skill 索引

### 设计（design）

暂无

### 开发（development）

| Skill | 说明 |
| --- | --- |
| [commit-message](skills/commit-message/SKILL.md) | 根据暂存区改动生成 Conventional Commits 提交信息 |
| [opengauss-cve-fix](skills/opengauss-cve-fix/SKILL.md) | 回补上游补丁修复 openGauss-third_party 组件 CVE，完成影响分析、编译验证和社区 PR |

### 测试（testing）

| Skill | 说明 |
| --- | --- |
| [opengauss-pr-review](skills/opengauss-pr-review/SKILL.md) | 依据 openGauss 官方规则检视 server PR，核对代码缺陷、升级兼容与测试证据 |
| [gitcode-ci-diagnose](skills/gitcode-ci-diagnose/SKILL.md) | 采集 GitCode PR 门禁状态、机器人报告和任务日志，辅助定位失败原因 |
| [opengauss-regression](skills/opengauss-regression/SKILL.md) | 在指定分支或转测包回归 openGauss 功能问题单，逐项核验 SQL 行为并交付实测证据 |

### 发布运维（release）

| Skill | 说明 |
| --- | --- |
| [opengauss-npu-index-build](skills/opengauss-npu-index-build/SKILL.md) | 构建和验证包含 GV NPU 向量索引、AGE、SPQ v2 的 openGauss CANN 镜像及安装包 |
| [opengauss-branching-deploy](skills/opengauss-branching-deploy/SKILL.md) | 在本地、Docker 或 K8s + Supabase 环境部署并验收 openGauss 数据分支 |
| [opengauss-build-deploy](skills/opengauss-build-deploy/SKILL.md) | 从源码编译 openGauss，部署单机或同机一主一备并验证 WAL 复制 |

### 协作文档（collaboration）

暂无

## 使用方法

把需要的 skill 目录复制到 Agent 的 skill 目录下即可。

## 贡献

欢迎提交新的 skill，请先阅读 [CONTRIBUTING.md](CONTRIBUTING.md)。

## License

本项目采用 [木兰宽松许可证第2版（Mulan PSL v2）](LICENSE)。
