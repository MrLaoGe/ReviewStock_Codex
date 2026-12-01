# 盘中案例结构

字段包括：股票名称、代码、标签、形态类型、盘中判断、决策词、Excel 关联、晚间验证点。

每个案例还应生成紧凑模型笔记：

- `model_candidate`：已有模型名或新假设。
- `validation_signal`：下一步验证信号。
- `failure_signal`：取消模型的信号。
- `holder_action`：持有者动作。
- `non_holder_action`：非持有者动作。

不要只保存故事，要保存之后能复用的决策逻辑。
