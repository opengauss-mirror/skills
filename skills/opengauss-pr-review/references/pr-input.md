# 输入、PR 获取和历史范围

## GitCode PR

1. 支持 `/pull/N`、`/pulls/N`。核对主机、owner/repo、本地 remote；裸编号只在已确认的 openGauss-server 仓库解释。远端 URL 凭据不写入报告。
2. 用可用连接器、公开页面或受支持只读 API 取得 title/body、state、base ref/SHA、head SHA、issue，必要时 merge commit；不依赖单个连接器。
3. API 域名/认证会变，不沿用旧的“只支持查询 token”假设，不输出凭据、调用 git credential fill 或把 token 写到 URL/报告。认证不可用时可继续匿名读取公开 Git 对象，说明缺失元数据。
4. 目标分支取可信元数据或用户说明；查不到时先收集已知 head 和信息，再询问目标分支，不能默认 master。没有需求不妨碍已明确范围的正确性检查。

## 固定对象

本次核实 GitCode openGauss-server 实际存在 `refs/merge-requests/10284/head`。对待审 N 查询真实 ref：

```text
git ls-remote <verified-remote> refs/merge-requests/N/head refs/pull/N/head
```

选择实际存在的 ref，fetch 到独立引用；无匹配则使用已核实的 head SHA/源仓，不 clone 整个大型 fork，不切换用户分支。以下是命令形状，执行前替换占位符：

```text
git fetch --no-tags <verified-remote> +<advertised-pr-ref>:refs/opengauss-review/pr-N
git fetch --no-tags <verified-remote> +refs/heads/<target>:refs/opengauss-review/base-N
python -I <skill-dir>/scripts/collect_context.py --repo <repo> --base refs/opengauss-review/base-N --head refs/opengauss-review/pr-N
```

核对 fetch 后 head 与元数据一致；有新提交则刷新并重新固定。独立 refs 会被 fetch 更新，但工作树/索引/分支不改变。后续文件读取、报告和测试使用 SHA，不反复读取变化中的 ref。PowerShell 引用参数时注意引号，不混用 Bash `${VAR:-default}`；脚本以参数列表调用 Git。

## 已合入 PR

区分原提案与实际合入结果：

- merge commit：先核实对应 PR，再以 `--comparison exact --base <merge-sha>^1 --head <merge-sha>` 看实际结果。
- squash：核实对应提交，比较其父提交与该提交。
- rebase/多提交：从平台记录确定连续范围；不猜最近一次 merge。
- 原提案：使用保存的原比较基线/head 或已核实历史范围，说明不包含后续冲突解决。

今天目标分支与已合入 head 的 merge-base 可导致空 diff，这不是无缺陷证明。没有历史基线就说明缺失，不能把整个目标分支混进评审。

## 本地引用与浅仓库

基线取用户或明确上下文，没有依据就询问。head 可默认 HEAD，但记录 SHA。普通分支默认 merge-base，精确两提交用 `--comparison exact`。

浅克隆无 merge-base 时按需补齐历史；多个 merge-base 时脚本拒绝猜测，使用平台基线或指定精确范围。
