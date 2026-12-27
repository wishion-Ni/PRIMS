# AC01 采集清单核对工具 · v1 试验约定

仅处理编造的结构化快照。每次输入一个 UTF-8 JSON 对象。目标是说明计划中哪些成员得到了什么证据。报告完整仅表示该计划下的成员有明确匹配证据，不能据此判断实验成功、版本已保留或文件现在可打开。

## 基础接口

Python 3.11+，只用标准库。在 acquisition.py 提供纯函数 inspect_manifest(data: dict) -> dict。不读取文件、网络、数据库、环境、系统时间、预期输出或上一次调用的状态。不改变入参。相同输入得到相同 JSON 值，输入行次序不影响事件归类。比较对象键忽略顺序，列表按下述顺序。未知版本和无效输入抛出 ValueError，错误只含字段名与固定原因，避免回显素材。示例以 cases/open-scan.json 的 input 和 expected 为准。

- 输入字段仅 schema、run、snapshot、scan、plan、observations。schema 固定 acq-input/1。run、snapshot、slot、event、content_tag 都是本实验的非空短标识符，取 1–64 位 ASCII 字母、数字、点、连字符或下划线，区分大小写。标识符不作路径。scan 为 full、partial、offline 或 denied。后两者 observations 必须为空。full 表示合成清单覆盖声明的查找范围。
- plan 为非空有序数组。成员恰有 slot、role、delay_fs。slot 在本计划内唯一，role 为 signal、dark 或 reference，delay_fs 是整数飞秒或 null，拒绝布尔值。允许同一延迟有多个独立槽，未知值不补零。
- observations 为数组。每行恰有 slot、event、native_name、evidence、content_tag。native_name 是 1–256 个 Unicode 标量组成的原名，不含控制字符，不规范化、不拼接路径、不执行。evidence 枚举为 verified、writing、metadata_only、version_mismatch。verified 是上游明确给出的合成标记，不要求也不允许读取真实文件来证明它。content_tag 是合成内容标签，不代表科学身份或版本授权。
- 输出字段仅 schema=acq-report/1、run、snapshot、coverage、expected、verified、slots、unplanned。run、snapshot 照录。expected 和 verified 为计划成员数及状态为 verified 的成员数。slots 按计划顺序列出 {slot,state,events}，events 为该槽去重后按 ASCII 排序的事件 ID。unplanned 是不在计划内的事件 ID 去重排序列表，不改变计划分母。
- 同一 event 完全相同的重复行折叠，任意字段冲突则整个输入非法。不同 event 即使同名或同标签也保留。单槽有多个不同事件时保留全部 ID，state=ambiguous，不能猜最新的一个。只有一个事件时沿用其 evidence。没有事件时仅 full 可标 missing_at_scan，其余为 unknown。永远不能从缺测推断数值、丢失或删除。
- 每槽都是 verified 时 coverage=complete。存在 writing、metadata_only、version_mismatch、ambiguous 或 missing_at_scan 则为 partial。其他情况为 unknown。由此，只有部分扫描且已有明确异常时仍报 partial，单纯不可见则报 unknown。该结论只对本计划和本次快照有效。
- 初版上限为 10,000 个计划槽和 20,000 行观测，超限拒绝，不截断。输入对象只接受上述 JSON 类型，拒绝额外键、缺键、类型冒充和不支持的取值。后续 CLI 在解析前限制为 16 MiB，每次只处理一个 JSON 对象，拒绝重复键、非有限数、无效编码和尾随内容。

## 交接

保持 v1 输入输出稳定。跨快照差异、图表和人类说明一律用独立工具或独立输出实现。新需求可以提出 v2 对照文档，禁止悄悄改变 v1 含义。下游可仅取合成样例和报告自行复核。本约定不定义任何宿主应用的正式接口。
