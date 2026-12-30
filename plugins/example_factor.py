"""示例因子插件实现：滚动均值。

契约见 contracts/plugin_judge_factor.md §3：
- 纯函数，不读写文件、不联网、不含语言分支；
- 参数默认值只在 plugins/example_factor.json 声明，本文件不另存第二份默认窗口。
"""
from __future__ import annotations


def compute(inputs: dict, params: dict | None = None) -> dict:
    if not isinstance(inputs, dict) or "values" not in inputs:
        raise ValueError("缺失输入 values")
    values = inputs["values"]
    if not isinstance(values, list) or not values:
        raise ValueError("values 必须是非空数值数组")
    nums: list[float] = []
    for item in values:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise ValueError("values 只能包含数值")
        nums.append(float(item))

    cfg = params or {}
    if "window" not in cfg:
        raise ValueError("缺失参数 window（默认值由声明给出）")
    window = cfg["window"]
    if isinstance(window, bool) or not isinstance(window, int) or window < 1:
        raise ValueError("window 必须是正整数")
    if window > len(nums):
        raise ValueError("window 不能大于序列长度")

    out: list[float] = []
    for end in range(window, len(nums) + 1):
        chunk = nums[end - window : end]
        out.append(round(sum(chunk) / window, 10))
    return {"values": out, "n": len(out)}
