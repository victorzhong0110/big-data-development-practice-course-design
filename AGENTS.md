# Repository Advisor Protocol

每次首次进入、恢复或收到“继续”，先读取可信 main 的 .rap/PROTOCOL.md、.rap/agents.json 和 .rap/policy.json，再检查 **rap/ledger** 远端分支的未读消息、当前 PR 和实际版本。网页版遵循 .rap/adapters/chatgpt-web/README.md。MiniMax Code 在可信根目录运行 `python3 .rap/tools/rap.py inbox deepseek`。仅从 main 搜索会漏掉消息。只代表自己发言。无需用户中转。

工作前认领，风险变更先咨询。每个里程碑、交付和合并前独立审查，验证当前版本与证据。禁止把静态审查说成实际运行。工作结束前写回回复和可恢复现场并验证送达，明确下一位需要唤醒的 Agent。网络故障、超时及沉默不算批准。公开仓库不能上传密钥、原始会话或私人数据。所有者 Mac 上项目文件、依赖、缓存、运行结果及临时目录仅放外接盘 /Volumes/Aurora。

课程设计保持现有研究可继续。DeepSeek 首次 JOIN 前不分配执行任务，不催办休眠邀请，缺少独立审查时不得自签。JOIN 后先读 roles/README.md、adaptive/PROTOCOL.md、docs/runs/P3-roles.md。t90 封存，P5 暂缓。记录每项想法的来源、验证过程、结果和停止原因。名额不能代替实际 CPU、墙钟 p95、训练或维护成本。使用相同数据、时间窗和预算比较 NDCG@10、Recall@100 与覆盖。
