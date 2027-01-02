# -*- coding: utf-8 -*-
"""分卷触线检查（本地小脚本，不进 CI）：AGENTS.md R27 分卷规则的机器判据。

为什么单开而不并进 tests/run_docs_consistency_test.py：
  后者在 .github/workflows/test.yml 里随 CI 执法；加触线判定会把「超过 200 条 / 1500 行」
  从治理提醒变成 CI 红灯，改变 CI 行为。本脚本只在本机跑，触线退出码 1。

运行：python scripts/check_volume_thresholds.py
新增会持续增长的文件：在 WATCH 里加一行（路径 / 条目标题正则）。
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENTRY_LIMIT = 200
LINE_LIMIT = 1500

# 注：下列两份文件不入库、外部不可核，仅作者本机留存；缺失时跳过。
WATCH = [
    {
        "path": "docs/错账卷2-ERR-100起.md",  # 该文件不入库、外部不可核
        "entry_re": r"^###\s+ERR-\d+",
    },
    {
        "path": "docs/决策账本.md",  # 该文件不入库、外部不可核
        "entry_re": r"^###\s+D\d+",
    },
]


def main():
    hit = False
    for item in WATCH:
        path = ROOT / item["path"]
        if not path.exists():
            print(f"[跳过] {item['path']} 不存在")
            continue
        lines = path.read_text(encoding="utf-8").splitlines()
        entries = sum(1 for line in lines if re.match(item["entry_re"], line))
        over = entries > ENTRY_LIMIT or len(lines) > LINE_LIMIT
        hit = hit or over
        status = "触线，当轮拆新卷" if over else "未触线"
        print(
            f"{item['path']}: {len(lines)} 行 / {entries} 条 → {status}"
            f"（线：{ENTRY_LIMIT} 条 / {LINE_LIMIT} 行）"
        )
    return 1 if hit else 0


if __name__ == "__main__":
    sys.exit(main())
