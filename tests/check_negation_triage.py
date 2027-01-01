# -*- coding: utf-8 -*-
"""否定句分型校验（G3-3）：命中处数必须等于已分型条数，三类各至少一条。

读两份输入（均相对仓库根）：
  - docs/否定句分型清单.md
      §1「扫描范围」：本清单的扫描文件清单（唯一 owner，本脚本现读、不另存一份）
      §3「分型表」：每条含 编号/出处/原文摘录/分型/依据或阻碍位置/最小路径或可动路径/翻案条件
      §4「排除表」：明确排除的非否定句（疑问/成语/表头/条件从句/转述/状态术语）
  出处支持两种指针：`路径:行号` 或 `路径` §「章节标题」（章节指针要求在所指章节内摘录只落在一行）
  - 扫描范围内的文档（按其相对路径现读）

判据：
  1. 每个扫描文件里每个「不能 / 不可 / 做不到」词面命中，必须被恰好一条分型条目或排除条目覆盖；
  2. 分型条目 1 条 = 1 处命中，原文摘录是该行原文的唯一子串且只含 1 个命中词；
  3. 分型只能是 能力否定 / 纪律否定 / 范围否定，三类各至少 1 条；
  4. 分型条目的依据、最小路径、翻案条件不得为空或占位符。

退出码：0 通过；1 校验失败；2 输入缺失或格式无法解析。

用法（仓库根）：
    python tests/check_negation_triage.py
    python tests/check_negation_triage.py --root D:/tmp/repo_copy
"""
import argparse
import re
import sys
from pathlib import Path

LIST_REL = Path("docs") / "否定句分型清单.md"
TOKEN_RE = re.compile(r"不能|不可|做不到")
SCOPE_HEADING = "## 1. 扫描范围"
REPORT_HEADING = "## 3. 分型表"
EXCLUDE_HEADING = "## 4. 排除表"

TYPES = ("能力否定", "纪律否定", "范围否定")
# 排除码表（owner 是本脚本；清单只引用）
EXCLUDE_CODES = {
    "Q": "疑问句",
    "I": "成语",
    "H": "表头",
    "C": "条件从句",
    "U": "转述",
    "S": "状态术语",
}
PLACEHOLDERS = {"", "-", "—", "无", "N/A", "n/a", "TODO"}


def split_sections(text):
    """按二级标题切块，返回 {标题整行: [行...]}（保持顺序）。"""
    sections = {}
    current = None
    for line in text.splitlines():
        if line.startswith("## "):
            current = line.strip()
            sections[current] = []
            continue
        if current is not None:
            sections[current].append(line)
    return sections


def find_section(sections, prefix):
    for heading, lines in sections.items():
        if heading.startswith(prefix):
            return lines
    return None


def strip_code(cell):
    cell = cell.strip()
    if len(cell) >= 2 and cell[0] == "`" and cell[-1] == "`":
        return cell[1:-1]
    return cell


def parse_table(lines):
    """解析 Markdown 表格，返回 (表头, 数据行列表)。"""
    header = None
    rows = []
    for line in lines:
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        parts = [cell.strip() for cell in stripped.strip("|").split("|")]
        if header is None:
            header = parts
            continue
        if all(set(part) <= set("-: ") for part in parts):
            continue
        rows.append(parts)
    return header, rows


def parse_source(raw):
    """解析出处：`路径:行号` 返回 (路径, 行号, None)；`路径` §「章节标题」返回 (路径, None, 章节标题)。"""
    raw = strip_code(raw).replace("\\", "/")
    if ":" in raw:
        path, _, line_no = raw.rpartition(":")
        try:
            return path.strip(), int(line_no.strip()), None
        except ValueError:
            return path.strip(), None, None
    if "§" in raw:
        path, _, section = raw.partition("§")
        path = path.strip().strip("`").strip()
        section = section.strip().strip("「」").strip()
        if path and section:
            return path, None, section
    return None, None, None


def resolve_section_lines(lines, section):
    """按章节标题定位正文（标题行本身不含在正文内），返回 [(行号, 行)]；找不到或命中多个标题返回 None。"""
    heads = []
    for idx, line in enumerate(lines, 1):
        match = re.match(r"^(#{1,6})\s+(.*)$", line.strip())
        if match:
            heads.append((idx, len(match.group(1)), match.group(2).strip()))
    hits = [h for h in heads if section in h[2]]
    if len(hits) != 1:
        return None
    start, level, _ = hits[0]
    body = []
    for idx in range(start + 1, len(lines) + 1):
        line = lines[idx - 1]
        match = re.match(r"^(#{1,6})\s+", line.strip())
        if match and len(match.group(1)) <= level:
            break
        body.append((idx, line))
    return body


def load_scope(sections):
    lines = find_section(sections, SCOPE_HEADING)
    if lines is None:
        return None
    scope = []
    for line in lines:
        match = re.match(r"^-\s+`([^`]+)`", line.strip())
        if match:
            scope.append(match.group(1).replace("\\", "/"))
    return scope


def check(root):
    list_path = root / LIST_REL
    if not list_path.is_file():
        print(f"[ERROR] 读不到清单：{list_path}")
        return 2
    text = list_path.read_text(encoding="utf-8", errors="ignore")
    sections = split_sections(text)

    scope = load_scope(sections)
    if not scope:
        print(f"[ERROR] 清单缺少「{SCOPE_HEADING}」或其中没有 `- \\`路径\\`` 条目")
        return 2
    report_lines = find_section(sections, REPORT_HEADING)
    if report_lines is None:
        print(f"[ERROR] 清单缺少「{REPORT_HEADING}」")
        return 2
    exclude_lines = find_section(sections, EXCLUDE_HEADING)
    if exclude_lines is None:
        print(f"[ERROR] 清单缺少「{EXCLUDE_HEADING}」")
        return 2

    files = {}
    for rel in scope:
        path = root / rel
        if not path.is_file():
            print(f"[ERROR] 扫描范围内的文件不存在：{rel}")
            return 2
        files[rel] = path.read_text(encoding="utf-8", errors="ignore").splitlines()

    # 预计算每个文件的词面命中与覆盖标记
    hits = {}
    covered = {}
    for rel, lines in files.items():
        for lineno, line in enumerate(lines, 1):
            matches = list(TOKEN_RE.finditer(line))
            if not matches:
                continue
            hits[(rel, lineno)] = line
            covered[(rel, lineno)] = [None] * len(matches)

    failures = []

    def locate(rel, lineno, section, raw_src, excerpt, label):
        """把出处解析为行号：行号指针直接校验范围；章节指针要求在所指章节内摘录只落在一行。"""
        if section is not None:
            body = resolve_section_lines(files[rel], section)
            if body is None:
                failures.append(f"{label} 的出处章节不存在或不唯一：{raw_src}")
                return None
            cands = [(n, line) for n, line in body if excerpt in line]
            if len(cands) != 1:
                failures.append(
                    f"{label} 的原文摘录在 {rel} §{section} 命中 {len(cands)} 行，应恰为 1 行：{excerpt}")
                return None
            lineno = cands[0][0]
        if lineno is None:
            failures.append(f"{label} 出处分无法解析：{raw_src}")
            return None
        if lineno < 1 or lineno > len(files[rel]):
            failures.append(f"{label} 出处行号越界：{rel}:{lineno}")
            return None
        return lineno

    def attribute(rel, lineno, excerpt, label, excerpt_kind):
        line = hits.get((rel, lineno))
        if line is None:
            failures.append(f"{label} 指向 {rel}:{lineno}，但该行不存在或没有命中词")
            return None, None
        if line.count(excerpt) != 1:
            failures.append(
                f"{label} 的原文摘录在 {rel}:{lineno} 出现 {line.count(excerpt)} 次，应为 1 次：{excerpt}")
            return None, None
        excerpt_tokens = list(TOKEN_RE.finditer(excerpt))
        if len(excerpt_tokens) != 1:
            failures.append(
                f"{label} 的原文摘录含 {len(excerpt_tokens)} 个命中词，应恰为 1 个（1 条 1 处）：{excerpt}")
            return None, None
        offset = line.find(excerpt)
        target = excerpt_tokens[0].start() + offset
        line_matches = list(TOKEN_RE.finditer(line))
        idx = next((i for i, m in enumerate(line_matches) if m.start() == target), None)
        if idx is None:
            failures.append(f"{label} 的摘录定位不到命中词：{rel}:{lineno}")
            return None, None
        if covered[(rel, lineno)][idx] is not None:
            failures.append(
                f"{label} 与 {covered[(rel, lineno)][idx]} 重复覆盖同一处命中：{rel}:{lineno}")
            return None, None
        covered[(rel, lineno)][idx] = label
        return excerpt_kind, idx

    # 分型表
    header, rows = parse_table(report_lines)
    expected_header = ["编号", "出处", "原文摘录", "分型", "依据 / 阻碍位置", "最小路径 / 可动路径", "翻案条件"]
    if header != expected_header:
        print(f"[ERROR] 分型表表头与预期不符：{header}")
        return 2

    seen_ids = set()
    type_counts = {t: 0 for t in TYPES}
    type_example = {}
    for cells in rows:
        if len(cells) != 7:
            failures.append(f"分型表列数不是 7：{' | '.join(cells)[:80]}")
            continue
        rid, raw_src, raw_excerpt, kind, basis, path, flip = cells
        if rid in seen_ids or not rid:
            failures.append(f"分型表编号为空或重复：{rid}")
        seen_ids.add(rid)
        rel, lineno, section = parse_source(raw_src)
        if rel is None:
            failures.append(f"{rid} 出处分无法解析：{raw_src}")
            continue
        if rel not in files:
            failures.append(f"{rid} 出处不在扫描范围：{rel}")
            continue
        excerpt = strip_code(raw_excerpt)
        lineno = locate(rel, lineno, section, raw_src, excerpt, rid)
        if lineno is None:
            continue
        if kind not in TYPES:
            failures.append(f"{rid} 分型不合法：{kind}")
            continue
        for name, value in (("依据/阻碍位置", basis), ("最小路径/可动路径", path), ("翻案条件", flip)):
            if value.strip() in PLACEHOLDERS:
                failures.append(f"{rid} 的「{name}」为空或占位符")
        kind_ok, _ = attribute(rel, lineno, excerpt, rid, kind)
        if kind_ok is not None:
            type_counts[kind] += 1
            type_example.setdefault(kind, (rid, f"{rel}:{lineno}"))

    # 排除表
    ex_header, ex_rows = parse_table(exclude_lines)
    expected_ex = ["编号", "出处", "原文摘录", "排除码", "理由"]
    if ex_header != expected_ex:
        print(f"[ERROR] 排除表表头与预期不符：{ex_header}")
        return 2

    ex_seen = set()
    ex_counts = {code: 0 for code in EXCLUDE_CODES}
    for cells in ex_rows:
        if len(cells) != 5:
            failures.append(f"排除表列数不是 5：{' | '.join(cells)[:80]}")
            continue
        xid, raw_src, raw_excerpt, code, reason = cells
        if xid in ex_seen or not xid:
            failures.append(f"排除表编号为空或重复：{xid}")
        ex_seen.add(xid)
        if code not in EXCLUDE_CODES:
            failures.append(f"{xid} 排除码不在码表内：{code}")
            continue
        if reason.strip() in PLACEHOLDERS:
            failures.append(f"{xid} 的排除理由为空或占位符")
        rel, lineno, section = parse_source(raw_src)
        if rel is None or rel not in files:
            failures.append(f"{xid} 出处无法解析或不在扫描范围：{raw_src}")
            continue
        excerpt = strip_code(raw_excerpt)
        lineno = locate(rel, lineno, section, raw_src, excerpt, xid)
        if lineno is None:
            continue
        code_ok, _ = attribute(rel, lineno, excerpt, xid, code)
        if code_ok is not None:
            ex_counts[code] += 1

    # 覆盖检查：每处命中必须恰被覆盖一次
    total_occ = 0
    total_lines = 0
    uncovered = []
    for key, marks in covered.items():
        total_occ += len(marks)
        total_lines += 1
        missing = sum(1 for mark in marks if mark is None)
        if missing:
            uncovered.append((key, missing, len(marks)))
    for (rel, lineno), missing, total in uncovered:
        failures.append(f"{rel}:{lineno} 有 {missing}/{total} 处命中未被分型或排除")

    for kind in TYPES:
        if type_counts[kind] < 1:
            failures.append(f"三类中「{kind}」示例不足 1 条（实为 {type_counts[kind]}）")

    if failures:
        for failure in failures:
            print(f"[FAIL] {failure}")
        print(f"[FAIL] 校验失败：{len(failures)} 项")
        return 1

    classified = sum(type_counts.values())
    excluded = sum(ex_counts.values())
    print(f"[OK] 扫描范围 {len(scope)} 个文件（读自清单「{SCOPE_HEADING}」）")
    print(f"[OK] 候选命中 {total_occ} 处 / {total_lines} 行")
    detail = " ｜ ".join(f"{code}({EXCLUDE_CODES[code]}) {n}" for code, n in ex_counts.items())
    print(f"[OK] 排除非否定句 {excluded} 处：{detail}")
    print(f"[OK] 否定句命中 {classified} 处 = 已分型 {classified} 条；"
          f"三类：能力否定 {type_counts['能力否定']} ｜ 纪律否定 {type_counts['纪律否定']} ｜ "
          f"范围否定 {type_counts['范围否定']}")
    examples = " ｜ ".join(
        f"{kind} {type_example[kind][0]}({type_example[kind][1]})" for kind in TYPES)
    print(f"[OK] 三类各至少一条示例并附出处：{examples}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="否定句分型校验（G3-3）")
    parser.add_argument("--root", default=str(Path(__file__).resolve().parent.parent),
                        help="仓库根目录（默认：本脚本的上级目录）")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    if not root.is_dir():
        print(f"[ERROR] 根目录不存在：{root}")
        return 2
    return check(root)


if __name__ == "__main__":
    sys.exit(main())
