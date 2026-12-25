"""规则集回归锁 + 判据修订差异复算。

用法：
    python tests/run_ruleset_regression.py
        英文回归锁（原有功能）：97 条英文样本与改造前基线逐条比对。
    python tests/run_ruleset_regression.py --verify-registry
        按 data/ruleset_regression_diff.json 复算每条判据修订的改前/改后差异，
        并核对登记哈希与工作区当前规则集/判据正文是否仍等于最新登记的改后哈希。
    python tests/run_ruleset_regression.py --write-registry
        同 --verify-registry 的复算，但把 summary / changes 写回登记 JSON。
    python tests/run_ruleset_regression.py --print-diff <revision_id>
        只打印某条修订的复算结果 JSON。

口径（--verify-registry / --write-registry / --print-diff）：
- 改前/改后规则集、判据正文、引擎、语料一律从登记里写死的 git 提交取 blob 字节
  （LF 口径），不读工作区字节，因此换机或换行尾设置不影响复算。
- 每条样本的判定比较 emitted / reason / action / subject / value_kind 五项。
- 工作区漂移检查把工作区字节 CRLF→LF 归一后再算哈希，与 git blob 口径一致。
- 退出码：0 一致；1 不一致或工作区漂移；2 取不到 git 对象、登记文件损坏或参数错误。

英文回归锁（无参数默认模式）口径见原说明：
基准 tests/fixtures/timeline_en_baseline.json 由改造前的 rules_v2 生成，
记录 4 套基准样本（dev / test / val / def）共 97 条的逐条判定。
判据与引擎解耦后（rulesets/en.json），这里任何一格变化都说明重构改了行为，必须修回去。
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
from timeline import Ruleset, build_event, load_ruleset  # noqa: E402

SETS = {
    "dev": "benchmark_items.json",
    "test": "benchmark_items_test.json",
    "val": "benchmark_items_val.json",
    "def": "benchmark_items_def.json",
}

DEFAULT_REGISTRY = ROOT / "data" / "ruleset_regression_diff.json"
VERDICT_FIELDS = ("emitted", "reason", "action", "subject", "value_kind")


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


def compute_revision(rev: dict) -> dict:
    """按登记里写死的提交复算一条修订，返回 {id, summary, changes}。"""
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

    rs_before_blob = checked_blob(
        before["commit"], rs_path, before.get("ruleset_sha256"), f"{rid} ruleset(before)"
    )
    rs_after_blob = checked_blob(
        after["commit"], rs_path, after.get("ruleset_sha256"), f"{rid} ruleset(after)"
    )
    rs_before = Ruleset(json.loads(rs_before_blob.decode("utf-8")))
    rs_after = Ruleset(json.loads(rs_after_blob.decode("utf-8")))
    if rs_before.version != before.get("ruleset_version"):
        raise RegistryError(
            f"{rid} 改前规则集版本不符：登记={before.get('ruleset_version')} 文件={rs_before.version}"
        )
    if rs_after.version != after.get("ruleset_version"):
        raise RegistryError(
            f"{rid} 改后规则集版本不符：登记={after.get('ruleset_version')} 文件={rs_after.version}"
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

    start = dt.date.fromisoformat(corpus["window_start"])
    end = dt.date.fromisoformat(corpus["window_end"])
    changes = []
    emitted_before = 0
    emitted_after = 0
    for idx, item in enumerate(rows):
        raw = to_raw(item)
        vb = verdict(raw, start, end, rs_before)
        va = verdict(raw, start, end, rs_after)
        emitted_before += int(vb["emitted"])
        emitted_after += int(va["emitted"])
        if vb != va:
            fields = [k for k in VERDICT_FIELDS if vb[k] != va[k]]
            changes.append(
                {
                    "id": str(item.get("id") or f"#{idx + 1}"),
                    "changed_fields": fields,
                    "before": vb,
                    "after": va,
                }
            )

    summary = {
        "total": len(rows),
        "changed": len(changes),
        "unchanged": len(rows) - len(changes),
        "emitted_before": emitted_before,
        "emitted_after": emitted_after,
        "emitted_flipped": sum(1 for c in changes if "emitted" in c["changed_fields"]),
        "changed_ids": [c["id"] for c in changes],
    }
    return {"id": rid, "summary": summary, "changes": changes}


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
        got = compute_revision(rev)
        stored_changes = rev.get("changes") or []
        ok = rev.get("summary") == got["summary"] and stored_changes == got["changes"]
        if rev.get("summary") != got["summary"]:
            failed = True
            print(
                f"[FAIL] {rid} summary 与复算不一致\n"
                f"  登记={json.dumps(rev.get('summary'), ensure_ascii=False, sort_keys=True)}\n"
                f"  复算={json.dumps(got['summary'], ensure_ascii=False, sort_keys=True)}"
            )
        if stored_changes != got["changes"]:
            failed = True
            print(
                f"[FAIL] {rid} changes 与复算不一致"
                f"（登记 {len(stored_changes)} 条，复算 {len(got['changes'])} 条）"
            )
            for c in got["changes"]:
                if c not in stored_changes:
                    print(f"  - 复算独有 {c['id']}: {c['before']} -> {c['after']}")
            for c in stored_changes:
                if c not in got["changes"]:
                    print(f"  - 登记独有 {c.get('id')}: {c.get('before')} -> {c.get('after')}")
        if ok:
            s = got["summary"]
            print(
                f"[OK] {rid} 总 {s['total']} ｜ 变 {s['changed']} ｜ 未变 {s['unchanged']}"
                f" ｜ emitted 翻转 {s['emitted_flipped']} ｜ "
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
        f"[OK] 登记表 {len(revisions)} 条修订复算一致；"
        f"工作区 {len(latest)} 个规则集/判据正文文件等于最新登记的改后哈希"
    )
    return 0


def cmd_write(path: Path) -> int:
    registry = load_registry(path)
    revisions = registry.get("revisions")
    if not isinstance(revisions, list) or not revisions:
        raise RegistryError("登记表没有任何修订记录")
    for rev in revisions:
        got = compute_revision(rev)
        rev["summary"] = got["summary"]
        rev["changes"] = got["changes"]
    text = json.dumps(registry, ensure_ascii=False, indent=2) + "\n"
    path.write_bytes(text.encode("utf-8"))
    print(f"[OK] 已复算并写回 {len(revisions)} 条修订：{path}")
    return 0


def cmd_print_diff(rev_id: str, path: Path) -> int:
    registry = load_registry(path)
    for rev in registry.get("revisions") or []:
        if rev.get("id") == rev_id:
            print(json.dumps(compute_revision(rev), ensure_ascii=False, indent=2))
            return 0
    raise RegistryError(f"登记表里没有修订 {rev_id}")


def run_en_baseline() -> int:
    """原有英文回归锁：97 条英文判定必须与改造前基线逐条一致。"""
    baseline = json.loads(
        (ROOT / "tests" / "fixtures" / "timeline_en_baseline.json").read_text(encoding="utf-8")
    )
    rs = load_ruleset("en")
    diffs = []
    checked = 0
    for tag, fn in SETS.items():
        items = json.loads((TIMELINE_DIR / fn).read_text(encoding="utf-8"))
        start, end = (dt.date.fromisoformat(x) for x in baseline[tag]["window"])
        for it in items:
            checked += 1
            raw = dict(it)
            raw["link"] = it["url"]
            got = verdict(raw, start, end, rs)
            want = baseline[tag]["items"][it["id"]]
            if got != want:
                diffs.append((tag, it["id"], want, got))
    if diffs:
        for tag, item_id, want, got in diffs:
            print(f"[FAIL] {tag}/{item_id}\n  want={want}\n  got ={got}")
        print(f"\n{len(diffs)}/{checked} 条判定变了")
        return 1
    print(f"[OK] {checked} 条英文判定与改造前逐条一致")
    return 0


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="规则集回归锁与判据修订差异复算")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--verify-registry", action="store_true", help="复算并核对判据修订登记表")
    group.add_argument("--write-registry", action="store_true", help="复算并把 summary/changes 写回登记表")
    group.add_argument("--print-diff", metavar="REVISION_ID", help="打印某条修订的复算差异 JSON")
    parser.add_argument("--registry", default=str(DEFAULT_REGISTRY), help="登记 JSON 路径")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        if args.verify_registry:
            return cmd_verify(Path(args.registry))
        if args.write_registry:
            return cmd_write(Path(args.registry))
        if args.print_diff:
            return cmd_print_diff(args.print_diff, Path(args.registry))
    except RegistryError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2
    except (OSError, KeyError, ValueError, json.JSONDecodeError) as exc:
        print(f"[ERROR] {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    return run_en_baseline()


if __name__ == "__main__":
    sys.exit(main())
