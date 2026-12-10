# PRIMS — Public Design Bootstrap v0.1.1

Personal Research Information Management System（暂定名）。DS-00 初始开发协作基线已获用户验收；尚处于软件设计阶段，不含真实科研数据。

## 从这里开始

- 人类：阅读 `governance/CHARTER.md`、`governance/USER_INTENT.md`、`governance/WORKFLOW.md`，确认边界。
- Agent：先读 `AGENTS.md`；从 `tasks/registry.json` 选择明确获准的任务；用 `python scripts/context.py build DS-02`（或 `py -3`）获得按需上下文。不要递归读取整个仓库。
- 查看状态及异常诊断：`python scripts/context.py status`（不等于验收）。
- 前置条件：`python scripts/context.py check DS-02`；DS-12 最终 R1 方案另用 `python scripts/context.py check DS-12 --phase final_r1_plan`。
- 结构检查：`python scripts/context.py validate`。
- 自检：`python -m unittest discover -s tests -v`。

只需 Python 3.10+ 标准库；不联网、不调用模型、不安装依赖、不修改仓库。无 Python 时手动读取对应任务、需求及决策即可。

权威来源：已接受的 `governance/requirements.json`、`architecture/decisions/registry.json`、`tasks/registry.json` 和对应版本的 Git/PR/CI 证据。`USER_INTENT.md` 保存公开版诉求索引；原始诉求应保存在仓库之外的私有来源档案（完整保留情况尚未独立核实），派生摘要不能覆盖原始诉求。所有公开提交遵循 `governance/PUBLICATION_POLICY.md`。治理基线已接受；技术需求及其他候选决策须按其自身状态判断。任务状态不代表软件已实现。

## 首次部署（历史步骤；现有仓库请 clone，不要重新初始化）

1. 在 GitHub 创建空的 PRIMS 仓库（公开版只允许公开安全内容）（不要初始化 README、license 或 gitignore）。
2. 将本包解压到新的本地目录，检查文件，运行上述 validate 和 tests；本地 git init、commit、push。
3. 为实际需要的 AI 客户端授权该仓库。不要授权真实科研文件目录；不要复制账号凭据至仓库。
4. 核验远端 main 与本地提交一致；通过任务注册表及 context.py status 查看当前状态，按授权任务继续。

不需要购买硬件或 API、不要求 DCO 就绪。第一版任务包通过仓库或手工发送；自动调度留待实际需要。

全局审计与整改在任务 PR 上评审，未合并前不改变 main 的权威状态。结构校验、前置条件和实际执行授权分别判断；上下文包中未嵌入的相关设计来源必须按指纹另行取得。
