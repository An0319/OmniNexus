"""一致率 / Cohen's κ 计算：两份标注逐条对齐。

口径固定为「严格三态」（是 / 不是 / 说不清），同时给出：
- 观察一致率（observed agreement）
- 期望一致率 pe 与 Cohen's κ
- 三值混淆矩阵
- 两侧各自的类别分布
- 「全判不是」常数基线：分别对 A、B 两侧的一致率，用来看 90% 门槛是否被基线轻松越过

可选 `--fold-unsure`：把「说不清」折成「不是」后再算一遍（属于换了问题，报告里必须并列标注）。

用法：
    python phase0/timeline/agreement_kappa.py --a labels_g.json --b labels_h.json
    python phase0/timeline/agreement_kappa.py --a labels_g.json --b labels_h.json --fold-unsure --out agreement.md
    python phase0/timeline/agreement_kappa.py --a labels_a.json --b labels_b.json --gate

退出码：0 正常；2 有 ID 对不上（缺条 / 多条）或取值无法归一。
加 --gate 时（G2-3 双标注门槛）：严格三态一致率 ≥ ROADMAP.md §2.2 第一关门槛 → 0（证据层），
低于门槛 → 1（观察层）；门槛从 ROADMAP.md 读取，不在本脚本另存数值；--gate 不可与 --fold-unsure 同用。
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
ROADMAP = ROOT / "ROADMAP.md"
sys.path.insert(0, str(HERE))

from normalize_labels import ALLOWED, load_labels  # noqa: E402


def _fold(value: str) -> str:
    return "不是" if value == "说不清" else value


def _kappa(counts_a: Counter, counts_b: Counter, n: int, agree: int) -> tuple[float, float, float]:
    if n == 0:
        return 0.0, 0.0, 0.0
    po = agree / n
    pe = sum((counts_a[c] / n) * (counts_b[c] / n) for c in ALLOWED)
    kappa = 0.0 if pe >= 1 else (po - pe) / (1 - pe)
    return po, pe, kappa


def compare(a_path: Path, b_path: Path, fold_unsure: bool = False) -> dict:
    a = load_labels(a_path)
    b = load_labels(b_path)
    map_a = {x["id"]: x["is_event"] for x in a["labels"]}
    map_b = {x["id"]: x["is_event"] for x in b["labels"]}
    ids = sorted(set(map_a) & set(map_b))
    missing_in_b = sorted(set(map_a) - set(map_b))
    missing_in_a = sorted(set(map_b) - set(map_a))

    rows = []
    for i in ids:
        va, vb = map_a[i], map_b[i]
        if fold_unsure:
            va, vb = _fold(va), _fold(vb)
        rows.append({"id": i, "a": va, "b": vb})

    counts_a = Counter(r["a"] for r in rows)
    counts_b = Counter(r["b"] for r in rows)
    agree = sum(r["a"] == r["b"] for r in rows)
    n = len(rows)
    po, pe, kappa = _kappa(counts_a, counts_b, n, agree)

    matrix = {
        x: {y: sum(1 for r in rows if r["a"] == x and r["b"] == y) for y in ALLOWED}
        for x in ALLOWED
    }
    disagreements = [r for r in rows if r["a"] != r["b"]]

    return {
        "a_file": str(a_path),
        "a_labeler": a["meta"].get("labeler"),
        "a_sha256": a["source_sha256"],
        "b_file": str(b_path),
        "b_labeler": b["meta"].get("labeler"),
        "b_sha256": b["source_sha256"],
        "fold_unsure": fold_unsure,
        "n": n,
        "agree": agree,
        "observed_agreement": po,
        "expected_agreement": pe,
        "kappa": kappa,
        "counts_a": dict(counts_a),
        "counts_b": dict(counts_b),
        "matrix": matrix,
        "baseline_all_no_vs_a": sum(1 for r in rows if r["a"] == "不是") / n if n else 0.0,
        "baseline_all_no_vs_b": sum(1 for r in rows if r["b"] == "不是") / n if n else 0.0,
        "missing_in_a": missing_in_a,
        "missing_in_b": missing_in_b,
        "unknown_a": a["unknown_values"],
        "unknown_b": b["unknown_values"],
        "disagreements": disagreements,
    }


def render_markdown(r: dict) -> str:
    lines = []
    lines.append("# 一致率 / κ 报告")
    lines.append("")
    if r["fold_unsure"]:
        lines.append("> **口径：二态折叠**——已把两侧「说不清」折成「不是」。这是换了问题，不能与严格三态混用。")
    else:
        lines.append("> **口径：严格三态**（是 / 不是 / 说不清）。一致率是「可复现性」，不是「准确率」。")
    lines.append("")
    lines.append(f"- A 侧：`{r['a_file']}`" + (f"（{r['a_labeler']}）" if r["a_labeler"] else ""))
    lines.append(f"- B 侧：`{r['b_file']}`" + (f"（{r['b_labeler']}）" if r["b_labeler"] else ""))
    lines.append(f"- 对齐条数：**{r['n']}**；一致 **{r['agree']}** 条")
    lines.append(f"- 观察一致率：**{r['observed_agreement']:.4f}**")
    lines.append(f"- 期望一致率 pe：{r['expected_agreement']:.4f}")
    lines.append(f"- Cohen's κ：**{r['kappa']:.4f}**")
    lines.append(
        f"- 「全判不是」基线：对 A 侧 {r['baseline_all_no_vs_a']:.4f}，对 B 侧 {r['baseline_all_no_vs_b']:.4f}"
    )
    lines.append("")
    lines.append("## 混淆矩阵（行=A，列=B）")
    lines.append("")
    lines.append("| A \\ B | " + " | ".join(ALLOWED) + " |")
    lines.append("|---|" + "---|" * len(ALLOWED))
    for x in ALLOWED:
        lines.append(f"| **{x}** | " + " | ".join(str(r["matrix"][x][y]) for y in ALLOWED) + " |")
    lines.append("")
    lines.append(f"- A 侧分布：{r['counts_a']}")
    lines.append(f"- B 侧分布：{r['counts_b']}")
    if r["missing_in_a"] or r["missing_in_b"]:
        lines.append("")
        lines.append(f"- A 缺、B 有：{r['missing_in_a']}")
        lines.append(f"- B 缺、A 有：{r['missing_in_b']}")
    lines.append("")
    lines.append(f"## 分歧清单（{len(r['disagreements'])} 条）")
    lines.append("")
    if r["disagreements"]:
        lines.append("| id | A | B |")
        lines.append("|---|---|---|")
        for d in r["disagreements"]:
            lines.append(f"| {d['id']} | {d['a']} | {d['b']} |")
    else:
        lines.append("无。")
    lines.append("")
    return "\n".join(lines)


def roadmap_agreement_threshold() -> float:
    """门槛唯一 owner 是 ROADMAP.md §2.2 第一关；从文件现读，不在脚本里存第二份。"""
    text = ROADMAP.read_text(encoding="utf-8")
    match = re.search(r"一致率\s*\*\*≥\s*([0-9]+)%", text)
    if not match:
        raise ValueError("ROADMAP.md 中找不到「一致率 **≥ N%」门槛")
    return int(match.group(1)) / 100.0


def main() -> int:
    ap = argparse.ArgumentParser(description="两份标注的一致率与 Cohen's κ")
    ap.add_argument("--a", required=True, help="A 侧标注文件")
    ap.add_argument("--b", required=True, help="B 侧标注文件")
    ap.add_argument("--fold-unsure", action="store_true", help="把「说不清」折成「不是」再算（换了问题）")
    ap.add_argument("--gate", action="store_true", help="按 ROADMAP.md §2.2 的严格三态一致率门槛判证据层/观察层")
    ap.add_argument("--out", default=None, help="输出 Markdown 路径；缺省打印到屏幕")
    args = ap.parse_args()

    if args.gate and args.fold_unsure:
        print("[agreement] --gate 只接受默认严格三态口径，不能与 --fold-unsure 同用", file=sys.stderr)
        return 2

    result = compare(Path(args.a), Path(args.b), fold_unsure=args.fold_unsure)
    report = render_markdown(result)
    if args.out:
        Path(args.out).write_text(report, encoding="utf-8")
        print(f"[agreement] n={result['n']} agree={result['agree']} "
              f"rate={result['observed_agreement']:.4f} kappa={result['kappa']:.4f} → {args.out}")
    else:
        print(report, end="")

    if result["unknown_a"] or result["unknown_b"]:
        print("[agreement] 有无法归一的取值（不是 是/不是/说不清）：", file=sys.stderr)
        if result["unknown_a"]:
            print(f"  - A：{result['unknown_a']}", file=sys.stderr)
        if result["unknown_b"]:
            print(f"  - B：{result['unknown_b']}", file=sys.stderr)
        return 2
    if result["missing_in_a"] or result["missing_in_b"]:
        print("[agreement] ID 对不上：", file=sys.stderr)
        if result["missing_in_a"]:
            print(f"  - A 缺、B 有：{result['missing_in_a']}", file=sys.stderr)
        if result["missing_in_b"]:
            print(f"  - B 缺、A 有：{result['missing_in_b']}", file=sys.stderr)
        return 2
    if args.gate:
        try:
            threshold = roadmap_agreement_threshold()
        except (OSError, ValueError) as exc:
            print(f"[agreement] 读取门槛失败：{exc}", file=sys.stderr)
            return 2
        layer = "证据层" if result["observed_agreement"] >= threshold else "观察层"
        print(
            f"[gate] 一致率={result['observed_agreement']:.4f} 门槛={threshold:.2f} "
            f"κ={result['kappa']:.4f} → {layer}"
        )
        return 0 if result["observed_agreement"] >= threshold else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
