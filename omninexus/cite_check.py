# -*- coding: utf-8 -*-
"""cite_check —— 「结论 → 指针」的阻塞式检查器（G1-1）。

判据 owner：本模块的 `REJECT_CODES`（拒绝码表）。G1-1 的完成判据写在
`docs/清单-动态行动清单-项目拆分.md`：只有论断没有指针的结论必须报错，补齐后通过，
单测覆盖三种指针。

三种指针，缺一种不算数：
1. `file`：文件相对路径 + 行号，文件必须存在、行号必须在 1..文件行数、文件必须入过库（git HEAD 里可见）；
2. `fingerprint`：文件相对路径 + 64 位小写 SHA256，必须等于磁盘字节，且文件必须入过库；
3. `command`：命令原文 + 退出码，退出码必须是 0（非零的命令不能拿来支撑结论）。

判定是阻塞式的：任一条不满足即拒绝，退出码非 0；不产出「待人工复核清单」，
每条拒绝都对应一个机器可判死的事实（文件在不在、行号越不越界、哈希等不等、入没入过库）。

刻意不做的三件事：
- 不解析结论正文里的数字（一条结论按 claim 粒度要求至少一条指针，正文怎么切不归本模块管）；
- 不重跑命令（重跑会引入新的运行时，检查器只核记录下来的退出码）；
- 不猜、不补默认值、不把「未核实」当通过。

用法：
    python -m omninexus.cite_check <结论.json> [更多文件 ...]
退出码：0 全过；1 有拒绝项或文件读取失败；2 没有给文件名（用法错误）。
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

POINTER_KINDS = ("file", "fingerprint", "command")

# 拒绝码表：owner 是本模块（G1-1 只要求检查器与单测，不另立口径正本）
REJECT_CODES = {
    "CITE-101": "顶层形状不合法：不是对象，缺 claims，或 claims 不是数组",
    "CITE-102": "claims 为空：一份结论至少要有一条 claim",
    "CITE-103": "claim 行形状不合法：缺 id / text / pointers，或 id / text 不是非空字符串",
    "CITE-104": "结论没有指针：pointers 缺失或为空（只有论断没有指针，按作废处理）",
    "CITE-111": "file 指针形状不合法：缺 path / line，path 不是非空字符串，或 line 不是从 1 起的整数",
    "CITE-112": "file 指针指向的文件读不到：绝对路径、越出仓库根、不存在，或不是文件",
    "CITE-113": "file 指针的行号越界：line 大于该文件总行数",
    "CITE-114": "指针指向的文件没有入过库：git HEAD 里没有它，外部读者核不到",
    "CITE-115": "无法判定文件是否入过库：git 不可用或仓库没有 HEAD（失败即拒收，不放行）",
    "CITE-121": "fingerprint 指针形状不合法：缺 path / sha256，或 sha256 不是 64 位小写十六进制",
    "CITE-122": "fingerprint 指针指向的文件读不到：绝对路径、越出仓库根、不存在，或不是文件",
    "CITE-123": "fingerprint 与磁盘字节不符：sha256 对不上",
    "CITE-131": "command 指针形状不合法：缺 cmd / exit_code，cmd 不是非空字符串，或 exit_code 不是整数",
    "CITE-132": "command 指针记录的是非零退出码：失败的命令不能用来支撑结论",
    "CITE-141": "指针本身不合法：不是对象，缺 kind，或 kind 不属于 file / fingerprint / command",
}

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class CiteRejected(ValueError):
    """结论缺指针或指针核不过时抛出；`findings` 是拒绝项列表，供调用方与测试逐项核对。"""

    def __init__(self, findings: list[dict]):
        self.findings = findings
        self.codes = [f["code"] for f in findings]
        lines = [f"[{f['code']}] {f['where']}: {f['message']}" for f in findings]
        super().__init__(f"结论被拒绝（{len(findings)} 项）：\n" + "\n".join(lines))


def _finding(code: str, where: str, message: str) -> dict:
    return {"code": code, "where": where, "message": message}


def _resolve(root: Path, rel: str) -> Path | None:
    """指针路径一律相对仓库根；绝对路径或跳出仓库根都按「读不到」处理。"""
    candidate = Path(rel)
    if candidate.is_absolute():
        return None
    target = (root / candidate).resolve()
    try:
        target.relative_to(root.resolve())
    except ValueError:
        return None
    return target


def _is_line(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def _is_exit_code(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _rel(path: str) -> str:
    """把指针里的路径归一成 git 的写法（正斜杠、无 ./ 前缀）。"""
    cleaned = path.replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned


def git_tracked(root: str | Path) -> set[str] | None:
    """返回 git HEAD 里可见的相对路径集合；git 不可用或没有 HEAD 时返回 None（调用方必须拒收）。"""
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), "ls-tree", "-r", "-z", "--name-only", "HEAD"],
            capture_output=True,
            timeout=120,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    raw = proc.stdout.decode("utf-8", errors="surrogateescape")
    return {p for p in raw.split("\0") if p}


def check_claims(doc, root: str | Path | None = None,
                 tracked: set[str] | None = None) -> list[dict]:
    """逐条核对一份结论文档，返回全部拒绝项（空列表＝通过）。

    一次收齐所有缺项，不在第一条就停——报错要给全，改的时候才能一次改完。
    `tracked` 只给测试与调用方显式注入用；不给时由本模块跑一次 git 取 HEAD 文件清单。
    """
    root = Path(root) if root is not None else ROOT
    findings: list[dict] = []

    def add(code: str, where: str, message: str) -> None:
        findings.append(_finding(code, where, message))

    state: dict = {"loaded": tracked is not None, "tracked": tracked}

    def tracked_set() -> set[str] | None:
        if not state["loaded"]:
            state["tracked"] = git_tracked(root)
            state["loaded"] = True
        return state["tracked"]

    def check_in_repo(where: str, path: str) -> None:
        known = tracked_set()
        if known is None:
            add("CITE-115", where, "git 里取不到 HEAD 文件清单，无法判定是否入过库（按拒收处理）")
        elif _rel(path) not in known:
            add("CITE-114", where,
                f"{path} 不在 git HEAD 里：该文件没入过库，外部读者按指针核不到（约定二）")

    if not isinstance(doc, dict):
        add("CITE-101", "doc", "顶层必须是 JSON 对象")
        return findings
    claims = doc.get("claims")
    if "claims" not in doc:
        add("CITE-101", "claims", "缺 claims 数组")
        return findings
    if not isinstance(claims, list):
        add("CITE-101", "claims", "claims 必须是数组")
        return findings
    if not claims:
        add("CITE-102", "claims", "claims 为空；至少要有一条结论")
        return findings

    for i, claim in enumerate(claims):
        where = f"claims[{i}]"
        if not isinstance(claim, dict):
            add("CITE-103", where, "claim 必须是对象")
            continue
        missing = [k for k in ("id", "text") if k not in claim]
        if missing:
            add("CITE-103", where, "缺必填键 " + "、".join(missing))
        for key in ("id", "text"):
            if key in claim:
                value = claim[key]
                if not isinstance(value, str) or not value.strip():
                    add("CITE-103", where, f"{key} 必须是非空字符串")
        pointers = claim.get("pointers")
        if "pointers" not in claim:
            add("CITE-104", where, "没有 pointers；结论必须至少有一条指针")
            continue
        if not isinstance(pointers, list):
            add("CITE-103", where, "pointers 必须是数组")
            continue
        if not pointers:
            add("CITE-104", where, "pointers 为空；只有论断没有指针的结论按作废处理")
            continue

        for j, pointer in enumerate(pointers):
            pwhere = f"{where}.pointers[{j}]"
            if not isinstance(pointer, dict):
                add("CITE-141", pwhere, "指针必须是对象")
                continue
            kind = pointer.get("kind")
            if kind not in POINTER_KINDS:
                add("CITE-141", pwhere,
                    f"kind 必须是 file / fingerprint / command，收到 {kind!r}")
                continue

            if kind == "file":
                problematic = [k for k in ("path", "line") if k not in pointer]
                if problematic:
                    add("CITE-111", pwhere, "缺必填键 " + "、".join(problematic))
                path = pointer.get("path")
                path_ok = isinstance(path, str) and bool(path.strip())
                if "path" in pointer and not path_ok:
                    add("CITE-111", pwhere, f"path 必须是非空字符串，收到 {path!r}")
                line = pointer.get("line")
                line_ok = _is_line(line)
                if "line" in pointer and not line_ok:
                    add("CITE-111", pwhere, f"line 必须是从 1 起的整数，收到 {line!r}")
                if not path_ok:
                    continue
                target = _resolve(root, path)
                if target is None or not target.is_file():
                    add("CITE-112", pwhere, f"文件读不到：{path}")
                    continue
                if line_ok:
                    total = len(target.read_text(encoding="utf-8", errors="replace").splitlines())
                    if line > total:
                        add("CITE-113", pwhere, f"line={line} 越界，{path} 只有 {total} 行")
                check_in_repo(pwhere, path)

            elif kind == "fingerprint":
                problematic = [k for k in ("path", "sha256") if k not in pointer]
                if problematic:
                    add("CITE-121", pwhere, "缺必填键 " + "、".join(problematic))
                path = pointer.get("path")
                path_ok = isinstance(path, str) and bool(path.strip())
                if "path" in pointer and not path_ok:
                    add("CITE-121", pwhere, f"path 必须是非空字符串，收到 {path!r}")
                sha = pointer.get("sha256")
                sha_ok = isinstance(sha, str) and bool(_SHA256_RE.match(sha))
                if "sha256" in pointer and not sha_ok:
                    add("CITE-121", pwhere, f"sha256 必须是 64 位小写十六进制，收到 {sha!r}")
                if not path_ok:
                    continue
                target = _resolve(root, path)
                if target is None or not target.is_file():
                    add("CITE-122", pwhere, f"文件读不到：{path}")
                    continue
                if sha_ok:
                    actual = hashlib.sha256(target.read_bytes()).hexdigest()
                    if sha != actual:
                        add("CITE-123", pwhere, f"sha256 与磁盘字节不符（文件实际 {actual}）")
                check_in_repo(pwhere, path)

            else:  # command
                problematic = [k for k in ("cmd", "exit_code") if k not in pointer]
                if problematic:
                    add("CITE-131", pwhere, "缺必填键 " + "、".join(problematic))
                cmd = pointer.get("cmd")
                if "cmd" in pointer and (not isinstance(cmd, str) or not cmd.strip()):
                    add("CITE-131", pwhere, f"cmd 必须是非空字符串，收到 {cmd!r}")
                exit_code = pointer.get("exit_code")
                exit_ok = _is_exit_code(exit_code)
                if "exit_code" in pointer and not exit_ok:
                    add("CITE-131", pwhere, f"exit_code 必须是整数，收到 {exit_code!r}")
                elif exit_ok and exit_code != 0:
                    add("CITE-132", pwhere,
                        f"exit_code={exit_code}；失败的命令不能用来支撑结论")

    return findings


def assert_claims(doc, root: str | Path | None = None,
                  tracked: set[str] | None = None) -> dict:
    """通过则原样返回文档；缺指针或指针核不过即抛 `CiteRejected`（拒绝，不是 warning）。"""
    findings = check_claims(doc, root=root, tracked=tracked)
    if findings:
        raise CiteRejected(findings)
    return doc


def check_file(path: str | Path, root: str | Path | None = None) -> list[dict]:
    """读一份结论 JSON 并核对；JSON 本身读不了时抛 OSError / JSONDecodeError。"""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    return check_claims(doc, root=root)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or any(a in ("-h", "--help") for a in args):
        print("用法：python -m omninexus.cite_check <结论.json> [更多 ...]")
        print("判据：本模块 REJECT_CODES；一条结论至少要有一条 file / fingerprint / command 指针")
        return 2 if not args else 0

    ok = True
    for path in args:
        try:
            findings = check_file(path)
        except (OSError, json.JSONDecodeError) as exc:
            print(f"{path}：读取失败 —— {exc}")
            ok = False
            continue
        if not findings:
            doc = json.loads(Path(path).read_text(encoding="utf-8"))
            claims = doc.get("claims") if isinstance(doc, dict) else []
            pointers = sum(len(c.get("pointers") or []) for c in claims
                           if isinstance(c, dict) and isinstance(c.get("pointers"), list))
            print(f"{path}：通过（{len(claims)} 条结论、{pointers} 条指针全过）")
            continue
        ok = False
        print(f"{path}：拒绝（{len(findings)} 项）")
        for f in findings:
            print(f"  [{f['code']}] {f['where']}: {f['message']}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
