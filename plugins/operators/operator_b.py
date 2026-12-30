"""只读 AI 操作员 B：分块流式读取，返回与 A 相同的 file_stats。

协议见 contracts/plugin_ai_operator.md：stdin 一个任务 JSON，stdout 一个结果 JSON。
只读：本文件不写文件、不联网、不调用子进程；实现路径与 A 不同，用于验证只换声明即可替换。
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
    digest = hashlib.sha256()
    total = 0
    newlines = 0
    tail = b""
    try:
        with open(path, "rb") as handle:
            while True:
                chunk = handle.read(65536)
                if not chunk:
                    break
                digest.update(chunk)
                total += len(chunk)
                newlines += chunk.count(b"\n")
                tail = chunk[-1:]
    except OSError as exc:
        print(json.dumps({"ok": False, "error_code": "OP_TASK_ERROR", "message": "读取失败: %s" % exc}, ensure_ascii=False))
        return 0
    lines = newlines + (1 if total and tail != b"\n" else 0)
    result = {
        "path": path,
        "bytes": total,
        "lines": lines,
        "sha256": digest.hexdigest(),
    }
    print(json.dumps({"ok": True, "result": result}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
