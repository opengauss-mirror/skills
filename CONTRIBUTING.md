# 贡献指南

## 新增 skill

1. 复制 `template/` 到 `skills/<skill-name>/`。
2. 编写 `SKILL.md`，填写 frontmatter 和正文。
3. 在 README 的「Skill 索引」中对应环节下加一行。
4. 提交 PR。

## 命名规范

- 目录名使用 kebab-case，例如 `unit-test-generator`。
- 目录名必须与 frontmatter 中的 `name` 一致。
- 名称全局唯一，不加环节前缀（如不要用 `test-xxx`），以便以后调整分类时无需改名。

## Frontmatter

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `name` | 是 | 与目录名一致 |
| `description` | 是 | 说明做什么、何时使用；Claude 依据它判断是否触发 |
| `metadata.category` | 是 | 所属环节，取值见下表 |
| `metadata.tags` | 否 | 语言、框架等关键词 |

## 分类定义

| category | 环节 | 典型内容 |
| --- | --- | --- |
| `design` | 设计 | 需求分析、架构设计、接口设计、设计评审 |
| `development` | 开发 | 编码、重构、代码规范、git 操作 |
| `testing` | 测试 | 单元测试、集成测试、测试用例设计、代码审查 |
| `release` | 发布运维 | 构建、部署、发布说明、监控排障 |
| `collaboration` | 协作文档 | 技术文档、会议纪要、跨团队沟通 |

跨环节的 skill 选择最主要的一个环节即可，可在 `tags` 中补充其他环节。

## 编写建议

- `SKILL.md` 正文保持精简，详细资料放到 `references/`，按需引用。
- 可执行逻辑放到 `scripts/`，并在正文中说明调用方式。
- 写清楚"什么时候不要使用"，避免误触发。
- 至少给一个输入/输出示例。
- 不要在 skill 中包含密钥、内部地址等敏感信息。
