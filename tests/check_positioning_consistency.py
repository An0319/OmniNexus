# -*- coding: utf-8 -*-
"""定位唯一正本守卫：POSITION.md 是唯一基准，其它文件只能写指针。

规则（2026-12-03「定位一源四引」收口；2026-12-04 补三类拦截）：
  0. 公开树边界：被跟踪的文件清单（git ls-files）不得出现私人路径 docs/、本地资料/、接手必读.md；
     命中或取不到清单即失败退出。只看跟踪清单，不遍历磁盘（本地私有目录存在不等于被跟踪）。
  1. 基准：仓库根 POSITION.md 必须存在，且能解析出定位主句；缺失即失败，不静默跳过。
  2. 正例：其它文件写指向 POSITION.md 的指针（含 "POSITION.md" 字样）→ 通过。
  3. 反例一（异文）：任何 Markdown 文件里出现该主句的完整表述（含「可热插拔插件」），
     归一化（NFKC + 去空白/标点）后与基准不一致 → 失败，打印文件:行号与首个差异位置。
  4. 反例二（第二 owner）：任何 Markdown 文件把 docs/决策账本.md（该文件不入库、外部不可核）D11 写成定位权威
     （「以 D11 为准」「D11 是唯一 owner」「产品定义只认 D11」等）→ 失败，打印文件:行与实际句。
  5. 反例三（未标注全文副本）：出现与 POSITION.md 主句逐字相同的整句，但所在段落没有
     「历史引用」标记、文件头也没有指向 POSITION.md 的阅读约定 → 失败。
  6. 引用面自定义定义：「定位：」「定位 =」后接自定义定义（只在 POSITION_DOCS 枚举的
     6 个文件里检查）→ 失败；指向 POSITION.md 的指针、引号内引述不算定义。
  7. 文件头指针：声明或复述产品定位的文件（出现主句起始串、「信号台」「判得准赚钱」
     「定位主句」「定位唯一正本」「主用户」「跨域信息套利引擎」「实时预期差」或
     「产品定位是/为/：/＝/见/唯一」之一），其文件头 HEAD_LINES 行内必须出现指向
     POSITION.md 的指针 → 否则失败。
     已知局限：只能查「有没有指针」，查不出「指针后面仍写旧话」；标记是枚举式，
     未列出的新复述措辞不会被识别。

合法豁免（逐条可解释，不为全绿放宽到无效）：
  - 紧邻「历史引用」标记的段落；
  - 文件头带「阅读约定」且指向 POSITION.md 的历史正文（如 docs/复盘-产品定位漂移.md）；
  - DECISIONS.md 的「原文」列（账本存档，允许复制整句）；
  - 本地资料/临时文件-归档/ 与 临时文件-*（工作底稿，不属于对外引用面）。

覆盖边界：docs/、AGENTS.md、产品详细概念.md 被 .gitignore 排除，公开库不存在。
  缺失时显式打印跳过原因，不静默通过；本机存在时照常全量扫描。

为什么要有这条：2026-12-02 ROADMAP 依据一段「定位讨论」另写了「定位：状态追踪」，
把五类插件之一当成整个系统。多副本靠人眼守不住，2026-12-03 起改为单一正本
POSITION.md + 其余位置只写指针，本脚本把这条落成可执行检查。

用法：
    python tests/check_positioning_consistency.py
    python tests/check_positioning_consistency.py --root <临时副本目录>   # 反例验证
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 唯一基准（入库、可公开）。
BASELINE = "POSITION.md"

# 承载定位表述的引用面：下列 6 个文件只允许写指针；规则 6 只在这些文件里检查，
# 避免把「元素定位」「战略定位」这类同词异义误判为第二句产品定位。
POSITION_DOCS = {"README.md", "README.en.md", "ROADMAP.md", "AGENTS.md",
                 "docs/架构审计.md", "docs/决策账本.md", "docs/决策-形态选择.md"}
# 其中 docs/ 下文档（含 docs/决策账本.md）不入库、外部不可核；缺失时按 PRIVATE_DOCS 跳过。

# 被 .gitignore 排除、公开库不存在的私有文档；缺失时打印跳过原因。
PRIVATE_DOCS = ("AGENTS.md", "产品详细概念.md", "docs")

# 公开树边界：私人路径只认这三类，不扩大为通用扫描。
PRIVATE_TRACKED_PREFIXES = ("docs/", "本地资料/")
PRIVATE_TRACKED_FILES = {"接手必读.md"}

# 定位主句的固定起始串；到第一个句号结束，避免把正文里的部分引用误当主句。
START = "内核极简且稳定的跨域推理操作系统"
SENTENCE_RE = re.compile(re.escape(START) + r"[^。\r\n]*。")

# 只有瞄准主句的完整表述才纳入比对；正文里的半句引用不误报。
SENTENCE_MARK = "可热插拔插件"
# 历史存档标记：紧邻该标记的主句副本属于「历史引用」，不改写、不比对。
HISTORY_MARK = "历史引用"

# 文件头阅读约定：头部若干行同时出现 POSITION.md 与「阅读约定」，整文件视为历史正文。
HEAD_LINES = 15
HEAD_MARK = "阅读约定"

# 第二 owner 表述：把 D11 当定位权威。只在同一条分句内判断，避免跨句误伤。
# 「为准 / 只认 / owner」本身就指向归属；「权威」必须与定位主语同句，避免把
# 「架构审计/决策账本（不入库、外部不可核）是项目事实/决策的唯一权威（D11 等）」这类事实层表述误判为定位权威。
OWNER_RE = re.compile(r"唯一\s*[Oo]wner|定位\s*[Oo]wner|定义\s*[Oo]wner")
POS_SUBJECT_RE = re.compile(r"定位|产品定义|产品口径")
CLAUSE_RE = re.compile(r"[^。；\n]+")

# 扫描范围：仓库内 Markdown 文档；构建产物与本地临时稿不在公开引用面上。
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "dist", "build",
             ".trae", "__pycache__", "临时文件-归档"}
SKIP_PREFIX = "临时文件-"

# 「定位：」「定位 =」式自定义定义。
DEF_RE = re.compile(r"定位\s*[：:=]")

# 规则 7：声明或复述产品定位的标记；出现任一项即要求文件头有指向 POSITION.md 的指针。
RESTATE_MARKERS = (
    START,
    "信号台",
    "判得准赚钱",
    "定位主句",
    "定位唯一正本",
    "主用户",
    "跨域信息套利引擎",
    "实时预期差",
)
RESTATE_DEF_RE = re.compile(r"产品定位\s*(?:是|为|：|＝|=|见|唯一)")
# 引号内属引述，不是定义。
QUOTE_RES = [re.compile(r"「[^」]*」"), re.compile(r"“[^”]*”")]


def normalize(text: str) -> str:
    """去掉空白与标点，只留文字/数字，用于跨排版比对。"""
    text = unicodedata.normalize("NFKC", text)
    return re.sub(r"[^\w]", "", text)


def first_diff(actual: str, expected: str) -> str:
    """返回 actual 相对 expected 的首个差异位置，便于定位改错的那个字。"""
    n = min(len(actual), len(expected))
    for i in range(n):
        if actual[i] != expected[i]:
            return f"第 {i + 1} 个字符起不同：{actual[i:i + 10]!r} ≠ {expected[i:i + 10]!r}"
    if len(actual) != len(expected):
        return f"长度不同：{len(actual)} vs {len(expected)}"
    return "（无差异）"


def tracked_files(root: Path) -> list[str] | None:
    """返回被跟踪的文件清单（git ls-files -z）；git 不可用或失败返回 None（调用方按失败处理）。"""
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z"],
            capture_output=True, timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return [p for p in proc.stdout.decode("utf-8", errors="replace").split("\0") if p]


def find_private_tracked(paths: list[str]) -> list[str]:
    """从跟踪文件清单中筛出私人路径（docs/、本地资料/、接手必读.md）。"""
    hits: list[str] = []
    for raw in paths:
        rel = raw.replace("\\", "/")
        if rel.startswith("./"):
            rel = rel[2:]
        if rel.startswith(PRIVATE_TRACKED_PREFIXES) or rel in PRIVATE_TRACKED_FILES:
            hits.append(rel)
    return hits


def load_baseline(root: Path) -> tuple[str | None, str | None]:
    """读取 POSITION.md 中的正本原句；返回 (原句, 错误)。"""
    path = root / BASELINE
    if not path.is_file():
        return None, f"{BASELINE} 缺失：定位唯一正本不存在（不得静默跳过）"
    text = path.read_text(encoding="utf-8")
    m = SENTENCE_RE.search(text)
    if not m:
        return None, f"{BASELINE} 中未找到定位主句（应以「{START}」开头、以句号结尾）"
    return m.group(0), None


def iter_markdown(root: Path):
    """遍历需要检查的 Markdown 文件，跳过基准文件与构建/临时目录。"""
    for path in sorted(root.rglob("*.md")):
        rel = path.relative_to(root).as_posix()
        if rel == BASELINE:
            continue
        if any(part in SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        if path.name.startswith(SKIP_PREFIX):
            continue
        yield path, rel


def has_history_marker(lines: list[str], lineno: int) -> bool:
    """主句所在行的前后两行内出现「历史引用」标记，视为历史存档。"""
    lo = max(0, lineno - 3)
    hi = min(len(lines), lineno + 2)
    return any(HISTORY_MARK in lines[i] for i in range(lo, hi))


def has_head_convention(lines: list[str]) -> bool:
    """文件头是否带指向 POSITION.md 的「阅读约定」，是则整文件属历史正文。"""
    head = "\n".join(lines[:HEAD_LINES])
    return BASELINE in head and HEAD_MARK in head


def has_head_pointer(lines: list[str]) -> bool:
    """文件头若干行内是否出现指向 POSITION.md 的指针。"""
    return BASELINE in "\n".join(lines[:HEAD_LINES])


def restatement_hit(lines: list[str]) -> int | None:
    """返回首个声明或复述产品定位的行号；无则返回 None。"""
    for i, line in enumerate(lines, 1):
        if any(m in line for m in RESTATE_MARKERS) or RESTATE_DEF_RE.search(line):
            return i
    return None


def is_second_owner(line: str) -> bool:
    """该行是否把 D11 写成定位权威（第二 owner）；历史引用、指针句与引号内引述不算。"""
    if BASELINE in line or HISTORY_MARK in line or "已迁" in line:
        return False
    if "D11" not in line:
        return False
    for cm in CLAUSE_RE.finditer(line):
        clause = cm.group(0)
        if "D11" not in clause:
            continue
        authority = ("为准" in clause or "只认" in clause
                     or OWNER_RE.search(clause) is not None
                     or (POS_SUBJECT_RE.search(clause) is not None and "权威" in clause))
        if not authority:
            continue
        for dm in re.finditer("D11", clause):
            # 引号内是在描述这条拦截规则本身，不是主张 D11 是定位权威。
            if inside_quote(line, cm.start() + dm.start()):
                continue
            return True
    return False


def in_decisions_original_column(rel: str, lines: list[str], lineno: int, raw: str) -> bool:
    """该主句是否位于 DECISIONS.md 的「原文」列（账本存档豁免）。"""
    if rel != "DECISIONS.md":
        return False
    col = None
    for line in lines:
        if line.lstrip().startswith("|") and "原文" in line:
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if "原文" in cells:
                col = cells.index("原文")
                break
    if col is None:
        return False
    row = lines[lineno - 1].strip()
    if not row.startswith("|"):
        return False
    cells = [c.strip() for c in row.strip().strip("|").split("|")]
    return col < len(cells) and raw in cells[col]


def inside_quote(line: str, idx: int) -> bool:
    """判断 idx 是否落在「」/“” 引号内（引述不等于定义）。"""
    return any(r.start() <= idx < r.end() for regex in QUOTE_RES for r in regex.finditer(line))


def check(root: Path, canonical: str) -> tuple[list[str], int, list[str]]:
    """返回 (错误列表, 已扫描文件数, 豁免明细)。"""
    errors: list[str] = []
    exemptions: list[str] = []
    canon_norm = normalize(canonical)
    scanned = 0

    for path, rel in iter_markdown(root):
        scanned += 1
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()

        if has_head_convention(lines):
            exemptions.append(f"{rel}：文件头阅读约定，整文件按历史正文豁免")
            continue

        # 规则 7：声明或复述定位的文件，文件头必须有指向 POSITION.md 的指针。
        if not has_head_pointer(lines):
            hit = restatement_hit(lines)
            if hit is not None:
                errors.append(
                    f"{rel}:{hit}：声明或复述产品定位，但文件头 {HEAD_LINES} 行内没有指向 {BASELINE} 的指针\n"
                    f"    实际：{lines[hit - 1].strip()}")

        # 规则 4：第二 owner 表述。
        for i, line in enumerate(lines, 1):
            if not is_second_owner(line):
                continue
            if has_history_marker(lines, i):
                exemptions.append(f"{rel}:{i}：紧邻「历史引用」标记")
                continue
            errors.append(
                f"{rel}:{i}：第二 owner 表述（把 D11 当定位权威，应指向 {BASELINE}）\n"
                f"    实际：{line.strip()}")

        # 规则 3 / 5：主句异文，或未标注的全文副本。
        for m in SENTENCE_RE.finditer(text):
            raw = m.group(0)
            if SENTENCE_MARK not in raw:
                continue
            lineno = text.count("\n", 0, m.start()) + 1
            if in_decisions_original_column(rel, lines, lineno, raw):
                exemptions.append(f"{rel}:{lineno}：「原文」列")
                continue
            if has_history_marker(lines, lineno):
                exemptions.append(f"{rel}:{lineno}：紧邻「历史引用」标记")
                continue
            norm = normalize(raw)
            if norm != canon_norm:
                errors.append(
                    f"{rel}:{lineno}：定位主句与 {BASELINE} 不一致\n"
                    f"    实际：{raw}\n"
                    f"    正本：{canonical}\n"
                    f"    {first_diff(norm, canon_norm)}")
            else:
                errors.append(
                    f"{rel}:{lineno}：未标注的定位主句全文副本"
                    f"（段落无「历史引用」、文件头无阅读约定）\n"
                    f"    实际：{raw}")

        # 规则 6：「定位：」「定位 =」式自定义定义（只在定位引用面内检查）。
        if rel not in POSITION_DOCS:
            continue
        for i, line in enumerate(lines, 1):
            for dm in DEF_RE.finditer(line):
                if BASELINE in line:
                    continue
                if inside_quote(line, dm.start()):
                    continue
                errors.append(
                    f"{rel}:{i}：出现「定位：」式自定义定义，应改为指向 {BASELINE} 的指针\n"
                    f"    行内容：{line.strip()}")

    return errors, scanned, exemptions


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT))
    args = ap.parse_args(argv)

    root = Path(args.root)
    if not root.is_dir():
        print(f"[positioning] 目录不存在：{root}", flush=True)
        return 2

    # 规则 0：被跟踪的文件清单不得出现私人路径（只看跟踪清单，不遍历磁盘）。
    tracked = tracked_files(root)
    if tracked is None:
        print("[positioning] 失败：取不到被跟踪的文件清单（git ls-files 失败），按失败处理", flush=True)
        return 1
    private_hits = find_private_tracked(tracked)
    if private_hits:
        print("[positioning] 失败：被跟踪的文件清单出现私人路径（docs/、本地资料/、接手必读.md）",
              flush=True)
        for rel in private_hits:
            print("  ✗ " + rel, flush=True)
        return 1

    # 公开库不含私有文档：缺失时显式说明跳过原因，不静默通过。
    for rel in PRIVATE_DOCS:
        if not (root / rel).exists():
            print(f"[positioning] 跳过：{rel} 未随公开仓库分发（.gitignore 排除），"
                  f"本机不存在；该范围不参与比对", flush=True)

    canonical, err = load_baseline(root)
    if err:
        print(f"[positioning] 失败：{err}", flush=True)
        return 1

    assert canonical is not None
    errors, scanned, exemptions = check(root, canonical)

    if errors:
        print("[positioning] 失败：发现定位第二句、第二 owner 或未标注副本", flush=True)
        for e in errors:
            print("  ✗ " + e, flush=True)
        return 1

    print(f"[positioning] 通过：唯一正本 {BASELINE}；已扫描 {scanned} 个 Markdown 文件，"
          f"豁免 {len(exemptions)} 处", flush=True)
    for e in exemptions:
        print(f"  · 豁免：{e}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
