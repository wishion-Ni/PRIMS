# PRIMS — Public Design Bootstrap v0.1.1

Personal Research Information Management System（暂定名）。这是 DS-00 开发协作基线的候选版本，不是科研管理软件，不含真实科研数据。

## 从这里开始

- 人类：阅读 `governance/CHARTER.md`、`governance/USER_INTENT.md`、`governance/WORKFLOW.md`，确认边界。
- Agent：先读 `AGENTS.md`；从 `tasks/registry.json` 选择明确获准的任务；用 `python scripts/context.py build DS-02`（或 `py -3`）获得按需上下文。不要递归读取整个仓库。
- 查看状态：`python scripts/context.py status`。
- 结构检查：`python scripts/context.py validate`。
- 自检：`python -m unittest discover -s tests -v`。

只需 Python 3.10+ 标准库；不联网、不调用模型、不安装依赖、不修改仓库。无 Python 时手动读取对应任务、需求及决策即可。

权威来源：已接受的 `governance/requirements.json`、`architecture/decisions/registry.json`、`tasks/registry.json` 和对应版本的 Git/PR/CI 证据。`USER_INTENT.md` 保存公开版诉求索引；原始诉求保存在仓库之外的私有来源档案，派生摘要不能覆盖它。所有公开提交遵循 `governance/PUBLICATION_POLICY.md`。当前是候选设计基线，需由用户确认及提交。初始任务状态不代表软件已实现。

## 启动顺序

1. 在 GitHub 创建空的 PRIMS 仓库（公开版只允许公开安全内容）（不要初始化 README、license 或 gitignore）。
2. 将本包解压到新的本地目录，检查文件，运行上述 validate 和 tests；本地 git init、commit、push。
3. 为实际需要的 AI 客户端授权该仓库。不要授权真实科研文件目录；不要复制账号凭据至仓库。
4. 核验远端 main 与本地提交一致；用户确认 DS-00 的初始基线后更新任务状态和基线记录，开始 DS-01/DS-02 设计。

不需要购买硬件或 API、不要求 DCO 就绪。第一版任务包通过仓库或手工发送；自动调度留待实际需要。
