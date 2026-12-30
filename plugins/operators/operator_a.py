"""只读 AI 操作员 A：整文件读取，返回 file_stats。

协议见 contracts/plugin_ai_operator.md：stdin 一个任务 JSON，stdout 一个结果 JSON。
只读：本文件不写文件、不联网、不调用子进程。
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path


def main() -> int:
    try:
        task = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError as exc:
        print(json.dumps({"ok": False, "error_code": "OP_TASK_ERROR", "message": "stdin 不是合法 JSON: %s" % exc}, ensure_ascii=False))
        return 0
    if task.get("op") != "file_stats":
        print(json.dumps({"ok": False, "error_code": "OP_TASK_ERROR", "message": "不支持的操作: %r" % task.get("op")}, ensure_ascii=False))
        return 0
    path = task.get("path")
    if not isinstance(path, str) or not path:
        print(json.dumps({"ok": False, "error_code": "OP_TASK_ERROR", "message": "缺少 path"}, ensure_ascii=False))
        return 0
    try:
        data = Path(path).read_bytes()
    except OSError as exc:
        print(json.dumps({"ok": False, "error_code": "OP_TASK_ERROR", "message": "读取失败: %s" % exc}, ensure_ascii=False))
        return 0
    if data and not data.endswith(b"\n"):
        lines = data.count(b"\n") + 1
    else:
        lines = data.count(b"\n")
    result = {
        "path": path,
        "bytes": len(data),
        "lines": lines,
        "sha256": hashlib.sha256(data).hexdigest(),
    }
    print(json.dumps({"ok": True, "result": result}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
