---
name: commit-message
description: 根据暂存区的改动生成符合 Conventional Commits 规范的提交信息。当用户要求写 commit message、提交代码或整理提交说明时使用。
metadata:
  category: development
  tags: [git, conventional-commits]
---

# Commit Message

## 适用场景

- 用户要求生成或润色 git 提交信息
- 用户要求"提交一下"且未提供提交信息

不适用：改写已推送的历史提交、生成 PR 描述。

## 步骤

1. 执行 `git diff --staged` 查看暂存区改动；如果暂存区为空，提示用户先 `git add`，不要自行暂存文件。
2. 判断改动类型：`feat` / `fix` / `docs` / `refactor` / `test` / `chore` 等。
3. 如果改动集中在某个模块，在类型后加 scope，例如 `fix(auth):`。
4. 标题行不超过 72 个字符，使用祈使语气，结尾不加句号。
5. 改动较复杂时，空一行后写正文，说明"为什么改"而不是逐行复述"改了什么"。
6. 包含不兼容变更时，在正文末尾加 `BREAKING CHANGE: <说明>`。

## 注意事项

- 一次提交包含多个不相关的改动时，建议用户拆分提交，而不是硬写成一条。
- 提交信息的语言跟随仓库已有提交的语言（先看 `git log --oneline -10`）。

## 示例

**改动：** 修复登录接口在 token 过期时返回 500 的问题

**输出：**

```
fix(auth): token 过期时返回 401 而不是 500

过期 token 在解析阶段抛出未捕获的异常，导致返回 500。
现在捕获 TokenExpiredError 并返回 401，前端可以据此跳转登录页。
```
