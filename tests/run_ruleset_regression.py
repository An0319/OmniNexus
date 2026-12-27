"""规则集回归锁 + 判据修订差异复算。

用法：
    python tests/run_ruleset_regression.py
        英文回归锁（默认模式）：按范围清单逐条比对英文判定与改造前基线。
    python tests/run_ruleset_regression.py --verify-registry
        按 data/ruleset_regression_diff.json 只核对登记写死的提交里各文件 blob 的
        SHA-256 与登记是否一致，并核对工作区当前规则集/判据正文是否等于最新登记的
        改后哈希。不加载、不解析、不实例化历史规则集，也不起 Ruleset。

英文回归锁（无参数默认模式）口径：
- 基准 tests/fixtures/timeline_en_baseline.json 由改造前的 rules_v2 生成，
  记录 4 套基准样本（dev / test / val / def）共 97 条的逐条判定。
- 97 条的逐条归属唯一 owner 是 tests/fixtures/timeline_en_scope.json（脚本现读，不把 id 列表写死在代码里）：
  * self_evident（85 条）：正文即标题（sha256(title) == excerpt_raw_sha256），用标题作 excerpt 复算并逐条比对；
  * local_body（6 条）：正文≠标题，按清单给出的本机路径与 JSON 指针取回正文、
    校验 sha256 == excerpt_raw_sha256 后参与比对；文件或字段不可得时打印
    「跳过 N 条（正文需本机提供）」，不算失败；取回的正文哈希不符按比对不一致处理；
  * excluded（6 条）：正文永久缺失，不比对；脚本打印剔除条数与去向（指向范围清单），不静默少跑。
- 判据与引擎解耦后（rulesets/en.json），任何一格变化都说明重构改了行为，必须修回去；
  比对逻辑与基线期望值均不改。
- 退出码：0 全部通过（含跳过）；1 有比对不一致（含取回正文哈希不符）；2 用法/读取错误
  （含范围清单与样本/基线对不上）。

口径（--verify-registry）：
- 全库唯一指纹口径：git blob 字节（LF）的 SHA-256。改前/改后规则集、判据正文、
  引擎、语料一律从登记里写死的 git 提交取 blob 字节（LF 口径），只比对 SHA-256
  （哈希覆盖的字节数即 blob 字节数），不读工作区字节；语料另核条数。历史规则集
  不加载、不解析、不实例化。
- 登记里的 summary / changes 是历史记录，本模式不重算、只保留原样；引擎字节变化
  但登记未声明 engine_changed=true 仍判不一致。
- 工作区漂移检查与指纹登记同一口径：工作区字节 CRLF→LF 归一再算 SHA-256，
  与 git blob 字节一致；不采用工作区原始字节哈希。
- 退出码：0 一致；1 不一致或工作区漂移；2 取不到 git 对象、登记文件损坏或参数错误。
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TIMELINE_DIR = ROOT / "phase0" / "timeline"
sys.path.insert(0, str(TIMELINE_DIR))

from eval_external_sample import to_raw  # noqa: E402
from timeline import build_event, load_ruleset  # noqa: E402

SETS = {
    "dev": "benchmark_items.json",
    "test": "benchmark_items_test.json",
    "val": "benchmark_items_val.json",
    "def": "benchmark_items_def.json",
}

DEFAULT_REGISTRY = ROOT / "data" / "ruleset_regression_diff.json"
DEFAULT_BASELINE = ROOT / "tests" / "fixtures" / "timeline_en_baseline.json"
DEFAULT_SCOPE = ROOT / "tests" / "fixtures" / "timeline_en_scope.json"
SCOPE_VALUES = ("self_evident", "local_body", "excluded")


class RegistryError(Exception):
    """登记表本身或 git 取数失败（退出码 2）。"""


def sha256_hex(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def git_blob(ref: str, path: str) -> bytes:
    try:
        proc = subprocess.run(["git", "show", f"{ref}:{path}"], cwd=ROOT, capture_output=True)
    except FileNotFoundError as exc:
        raise RegistryError("找不到 git 命令") from exc
    if proc.returncode != 0:
        msg = proc.stderr.decode("utf-8", "replace").strip()
        raise RegistryError(f"git show {ref}:{path} 失败：{msg}")
    return proc.stdout


def checked_blob(ref: str, path: str, want_sha: str | None, label: str) -> bytes:
    blob = git_blob(ref, path)
    got = sha256_hex(blob)
    if want_sha and got != want_sha:
        raise RegistryError(
            f"{label} 哈希与登记不符：登记={want_sha} 实际={got}（{ref}:{path}）"
        )
    return blob


def workspace_sha(path: str) -> str:
    """工作区文件按唯一口径算指纹：CRLF→LF 归一等价于 git blob 字节（LF）的 SHA-256。"""
    target = ROOT / path
    if not target.is_file():
        raise RegistryError(f"工作区缺少文件：{path}")
    return sha256_hex(target.read_bytes().replace(b"\r\n", b"\n"))


def verdict(raw: dict, start: dt.date, end: dt.date, rs) -> dict:
    ev, reason = build_event(raw, start, end, ruleset=rs)
    return {
        "emitted": ev is not None,
        "reason": reason,
        "action": ev["action"] if ev else None,
        "subject": ev["subject"] if ev else None,
        "value_kind": ev["value"]["kind"] if ev else None,
    }


def verify_revision(rev: dict) -> dict:
    """核对一条修订里登记写死的文件 blob 哈希，不加载/解析历史规则集。"""
    try:
        rid = rev["id"]
        before = rev["before"]
        after = rev["after"]
        corpus = rev["corpus"]
    except KeyError as exc:
        raise RegistryError(f"修订记录缺少字段 {exc}") from exc

    rs_path = before.get("ruleset_path") or after.get("ruleset_path")
    if not rs_path or rs_path != after.get("ruleset_path"):
        raise RegistryError(f"{rid} 改前/改后 ruleset_path 缺失或不一致")

    checked_blob(
        before["commit"], rs_path, before.get("ruleset_sha256"), f"{rid} ruleset(before)"
    )
    checked_blob(
        after["commit"], rs_path, after.get("ruleset_sha256"), f"{rid} ruleset(after)"
    )

    for side, rev_side in (("before", before), ("after", after)):
        if rev_side.get("criteria_path"):
            checked_blob(
                rev_side["commit"],
                rev_side["criteria_path"],
                rev_side.get("criteria_sha256"),
                f"{rid} criteria({side})",
            )

    engine = rev.get("engine") or {}
    if engine.get("path"):
        eb = checked_blob(
            before["commit"], engine["path"], engine.get("sha256_before"), f"{rid} engine(before)"
        )
        ea = checked_blob(
            after["commit"], engine["path"], engine.get("sha256_after"), f"{rid} engine(after)"
        )
        if eb != ea and not rev.get("engine_changed"):
            raise RegistryError(f"{rid} 改前/改后引擎字节不同，但登记未声明 engine_changed=true")

    corpus_blob = checked_blob(
        corpus["commit"], corpus["path"], corpus.get("sha256"), f"{rid} corpus"
    )
    data = json.loads(corpus_blob.decode("utf-8"))
    rows = data.get("items") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        raise RegistryError(f"{rid} 语料里没有 items 数组")
    rows = [x for x in rows if isinstance(x, dict)]
    if len(rows) != corpus.get("count"):
        raise RegistryError(
            f"{rid} 语料条数不符：登记={corpus.get('count')} 实际={len(rows)}"
        )
    return {"id": rid, "summary": rev.get("summary") or {}, "changes": rev.get("changes") or []}


def check_stored_summary(rid: str, summary: dict, changes: list) -> bool:
    """只查登记内 summary 与 changes 自洽，不重算历史判定。"""
    problems = []
    if summary.get("changed") != len(changes):
        problems.append(f"summary.changed={summary.get('changed')} 但 changes 有 {len(changes)} 条")
    if summary.get("total") != (summary.get("changed") or 0) + (summary.get("unchanged") or 0):
        problems.append(
            f"summary.total={summary.get('total')} 不等于 changed+unchanged="
            f"{(summary.get('changed') or 0) + (summary.get('unchanged') or 0)}"
        )
    ids = [c.get("id") for c in changes]
    if summary.get("changed_ids") != ids:
        problems.append(f"summary.changed_ids 与 changes 的 id 列表不一致")
    for p in problems:
        print(f"[FAIL] {rid} 登记内部不自洽：{p}")
    return not problems


def load_registry(path: Path) -> dict:
    if not path.is_file():
        raise RegistryError(f"登记文件不存在：{path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise RegistryError(f"登记文件不是合法 JSON：{exc}") from exc


def cmd_verify(path: Path) -> int:
    registry = load_registry(path)
    revisions = registry.get("revisions")
    if not isinstance(revisions, list) or not revisions:
        raise RegistryError("登记表没有任何修订记录")

    failed = False
    latest: dict[str, str] = {}
    for rev in revisions:
        rid = rev.get("id", "<无 id>")
        verify_revision(rev)
        stored_changes = rev.get("changes") or []
        if not check_stored_summary(rid, rev.get("summary") or {}, stored_changes):
            failed = True
        else:
            s = rev.get("summary") or {}
            print(
                f"[OK] {rid} 文件哈希与登记一致 ｜ 登记 总 {s.get('total')} ｜ 变 {s.get('changed')}"
                f" ｜ 未变 {s.get('unchanged')} ｜ emitted 翻转 {s.get('emitted_flipped')} ｜ "
                f"{rev['before'].get('ruleset_version')} → {rev['after'].get('ruleset_version')}"
            )
        after = rev.get("after") or {}
        if after.get("ruleset_path"):
            latest[after["ruleset_path"]] = after.get("ruleset_sha256")
        if after.get("criteria_path"):
            latest[after["criteria_path"]] = after.get("criteria_sha256")

    for rel_path, want in latest.items():
        got_sha = workspace_sha(rel_path)
        if got_sha != want:
            failed = True
            print(
                f"[FAIL] 工作区 {rel_path} 已变但登记表未追加："
                f"最新登记={want} 当前={got_sha}"
            )

    engine = (revisions[-1].get("engine") or {})
    if engine.get("path") and engine.get("sha256_after"):
        cur = workspace_sha(engine["path"])
        if cur != engine["sha256_after"]:
            print(
                f"[WARN] 引擎 {engine['path']} 自登记后已变："
                f"登记={engine['sha256_after']} 当前={cur}（复算仍以当前引擎执行）"
            )

    if failed:
        return 1
    print(
        f"[OK] 登记表 {len(revisions)} 条修订文件哈希与登记一致；"
        f"工作区 {len(latest)} 个规则集/判据正文文件等于最新登记的改后哈希"
    )
    return 0


def load_scope() -> dict:
    if not DEFAULT_SCOPE.is_file():
        raise RegistryError(f"范围清单不存在：{DEFAULT_SCOPE}")
    try:
        scope = json.loads(DEFAULT_SCOPE.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise RegistryError(f"范围清单不是合法 JSON：{exc}") from exc
    if not isinstance(scope, dict) or not isinstance(scope.get("entries"), list):
        raise RegistryError("范围清单缺少 entries 数组")
    return scope


def resolve_pointer(data, pointer: str):
    """按 JSON Pointer（数组下标 0 基）取值，返回 (是否取到, 值)。"""
    if not isinstance(pointer, str) or not pointer.startswith("/"):
        raise RegistryError(f"范围清单 pointer 非法：{pointer!r}")
    cur = data
    for raw in pointer.split("/")[1:]:
        token = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(cur, list):
            try:
                idx = int(token)
            except ValueError:
                return False, None
            if idx < 0 or idx >= len(cur):
                return False, None
            cur = cur[idx]
        elif isinstance(cur, dict):
            if token not in cur:
                return False, None
            cur = cur[token]
        else:
            return False, None
    return True, cur


def fetch_local_body(entry: dict) -> tuple[str, str, str | None]:
    """取回 local_body 正文，返回 (状态, 正文, 实际哈希)；状态为 ok / missing / mismatch。"""
    src = entry.get("source")
    if not isinstance(src, dict) or not src.get("path") or not src.get("pointer"):
        raise RegistryError(
            f"范围清单 {entry.get('set')}/{entry.get('id')} local_body 缺少 source.path / source.pointer"
        )
    target = ROOT / src["path"]
    if not target.is_file():
        return "missing", "", None
    data = json.loads(target.read_text(encoding="utf-8"))
    found, value = resolve_pointer(data, src["pointer"])
    if not found or not isinstance(value, str):
        return "missing", "", None
    got_sha = sha256_hex(value.encode("utf-8"))
    if got_sha != entry.get("excerpt_raw_sha256"):
        return "mismatch", value, got_sha
    return "ok", value, got_sha


def run_en_baseline() -> int:
    """英文回归锁：按范围清单逐条比对英文判定与改造前基线。"""
    baseline = json.loads(DEFAULT_BASELINE.read_text(encoding="utf-8"))
    scope = load_scope()
    entries: dict[tuple[str, str], dict] = {}
    for entry in scope["entries"]:
        if not isinstance(entry, dict):
            raise RegistryError("范围清单 entries 含非对象条目")
        tag, item_id, kind = entry.get("set"), entry.get("id"), entry.get("scope")
        if tag not in SETS:
            raise RegistryError(f"范围清单含未知样本集：{tag!r}")
        if not isinstance(item_id, str) or not item_id:
            raise RegistryError(f"范围清单含非法 id：{item_id!r}")
        if kind not in SCOPE_VALUES:
            raise RegistryError(f"范围清单 {tag}/{item_id} 的 scope 非法：{kind!r}")
        key = (tag, item_id)
        if key in entries:
            raise RegistryError(f"范围清单重复条目：{tag}/{item_id}")
        entries[key] = entry

    actual_counts = {"total": len(entries)}
    for kind in SCOPE_VALUES:
        actual_counts[kind] = sum(1 for e in entries.values() if e["scope"] == kind)
    if scope.get("counts") != actual_counts:
        raise RegistryError(
            f"范围清单 counts 与条目不符：声明={scope.get('counts')} 实际={actual_counts}"
        )

    rs = load_ruleset("en")
    diffs = []
    checked = 0
    checked_by_kind = {kind: 0 for kind in SCOPE_VALUES}
    skipped = []
    excluded = []
    used = set()
    for tag, fn in SETS.items():
        items = json.loads((TIMELINE_DIR / fn).read_text(encoding="utf-8"))
        start, end = (dt.date.fromisoformat(x) for x in baseline[tag]["window"])
        for it in items:
            key = (tag, it["id"])
            entry = entries.get(key)
            if entry is None:
                raise RegistryError(f"范围清单漏列条目：{tag}/{it['id']}")
            used.add(key)
            kind = entry["scope"]
            if kind == "excluded":
                if not entry.get("reason"):
                    raise RegistryError(f"范围清单 {tag}/{it['id']} 标记 excluded 但缺少 reason")
                excluded.append(f"{tag}/{it['id']}")
                continue
            raw = dict(it)
            raw["link"] = it["url"]
            if kind == "self_evident":
                if sha256_hex(it["title"].encode("utf-8")) != it.get("excerpt_raw_sha256"):
                    raise RegistryError(
                        f"范围清单 {tag}/{it['id']} 标为 self_evident，但 sha256(title) != excerpt_raw_sha256"
                    )
                raw["excerpt"] = it["title"]
            else:
                status, body, got_sha = fetch_local_body(entry)
                if status == "missing":
                    skipped.append(f"{tag}/{it['id']}")
                    continue
                if status == "mismatch":
                    checked += 1
                    diffs.append(
                        (
                            tag,
                            it["id"],
                            f"excerpt_raw_sha256={entry.get('excerpt_raw_sha256')}",
                            f"取回正文哈希不符：got={got_sha}",
                        )
                    )
                    continue
                raw["excerpt"] = body
            checked += 1
            checked_by_kind[kind] += 1
            got = verdict(raw, start, end, rs)
            want = baseline[tag]["items"][it["id"]]
            if got != want:
                diffs.append((tag, it["id"], want, got))

    extra = sorted(set(entries) - used)
    if extra:
        raise RegistryError(f"范围清单含样本文件里不存在的条目：{extra}")

    if skipped:
        print(f"[SKIP] 跳过 {len(skipped)} 条（正文需本机提供）：{', '.join(skipped)}")
    print(
        f"[INFO] 剔除 {len(excluded)} 条（正文永久缺失，名单与原因见 "
        f"tests/fixtures/timeline_en_scope.json）：{', '.join(excluded)}"
    )
    if diffs:
        for tag, item_id, want, got in diffs:
            print(f"[FAIL] {tag}/{item_id}\n  want={want}\n  got ={got}")
        print(f"\n{len(diffs)}/{checked} 条判定变了")
        return 1
    print(
        f"[OK] {checked} 条英文判定与改造前逐条一致"
        f"（self_evident {checked_by_kind['self_evident']} ｜ local_body {checked_by_kind['local_body']}"
        f" ｜ 跳过 {len(skipped)} ｜ 明示剔除 {len(excluded)}）"
    )
    return 0


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="规则集回归锁与判据修订差异复算")
    parser.add_argument(
        "--verify-registry",
        action="store_true",
        help="只核对判据修订登记表里写死提交的文件哈希与工作区漂移，不加载历史规则集",
    )
    parser.add_argument("--registry", default=str(DEFAULT_REGISTRY), help="登记 JSON 路径")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        if args.verify_registry:
            return cmd_verify(Path(args.registry))
    except RegistryError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2
    except (OSError, KeyError, ValueError, json.JSONDecodeError) as exc:
        print(f"[ERROR] {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    return run_en_baseline()


if __name__ == "__main__":
    sys.exit(main())
