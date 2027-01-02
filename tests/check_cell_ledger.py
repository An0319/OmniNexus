# -*- coding: utf-8 -*-
"""按格挂账检查（G3-1）：已打 ✓ 的验收格必须能在错账里指到相关条目，或写明零条。

读两份文件（均相对仓库根，均被 .gitignore 排除、不入库、外部不可核）：
  - docs/清单-最终产物清单.md              验收格状态的唯一 owner（§3 清单表）
  - docs/错账卷1-ERR-001-099.md              §二十五 挂载表、§十六 第 4 节未解决清单、条目编号（该文件不入库、外部不可核）
  - docs/错账卷2-ERR-100起.md                ERR-100 起条目编号（该文件不入库、外部不可核）

模式：
  默认      结构校验：每个 ✓ 格恰有一行挂载；条目编号在账内存在；
            收敛状态与 §十六 第 4 节未解决清单 / 例外结案清单一致；
            两份清单声明条数与解析数一致；例外结案条目正文必须有「终态：例外结案」标注
  --gate    收尾闸门：结构校验通过后，任一 ✓ 格仍有未收敛条目 → 退出码 1；
            「例外结案」是明确终态（历史不可改），单列展示、不阻断闸门

退出码：0 通过；1 校验失败；2 输入缺失或格式无法解析。

用法（仓库根）：
    python tests/check_cell_ledger.py
    python tests/check_cell_ledger.py --gate
    python tests/check_cell_ledger.py --root D:/tmp/repo_copy
"""
import argparse
import re
import sys
from pathlib import Path

CHECKLIST_REL = Path("docs") / "清单-最终产物清单.md"
LEDGER_RELS = [
    Path("docs") / "错账卷1-ERR-001-099.md",  # 该文件不入库、外部不可核
    Path("docs") / "错账卷2-ERR-100起.md",  # 该文件不入库、外部不可核
]

CELL_ROW_RE = re.compile(r"^\|\s*([✓✗☐])\s*\|\s*([^|]+?)\s*\|")
ERR_ID_RE = re.compile(r"ERR-\d{3}")
HEADING_ERR_RE = re.compile(r"^###\s+(ERR-\d{3})\b")
UNRESOLVED_RE = re.compile(r"\*\*未改 / 未解决\s+(\d+)\s*条\*\*：(.+?)。")
EXCEPTION_RE = re.compile(r"\*\*例外结案\s+(\d+)\s*条\*\*：(.+?)。")
TERMINAL_MARK_RE = re.compile(r"\*\*终态\*\*[：:]\s*例外结案")
MAPPING_HEADING_RE = re.compile(r"^##\s+二十五、")
ZERO_TOKEN = "零条"
ZERO_STATUS = "不适用（零条）"
STATUS_OK = "已收敛"
STATUS_BAD = "未收敛"
STATUS_EXCEPTION = "例外结案"


def parse_checklist(text):
    """返回 [(状态, 验收项)]，只取 §3 清单表里的 15 行。"""
    cells = []
    in_section = False
    for line in text.splitlines():
        if line.startswith("## "):
            in_section = line.strip().startswith("## 3.")
            continue
        if not in_section:
            continue
        match = CELL_ROW_RE.match(line)
        if match:
            cells.append((match.group(1), match.group(2)))
    return cells


def parse_unresolved(text):
    """从 §十六 第 4 节读「未改 / 未解决」清单；返回 (声明条数, {ERR-xxx})。"""
    for line in text.splitlines():
        match = UNRESOLVED_RE.search(line)
        if not match:
            continue
        declared = int(match.group(1))
        ids = {f"ERR-{num}" for num in re.findall(r"\d{3}", match.group(2))}
        return declared, ids
    return None, None


def parse_exceptions(text):
    """从 §十六 第 4 节读「例外结案」清单；返回 (声明条数, {ERR-xxx})。"""
    for line in text.splitlines():
        match = EXCEPTION_RE.search(line)
        if not match:
            continue
        declared = int(match.group(1))
        ids = {f"ERR-{num}" for num in re.findall(r"\d{3}", match.group(2))}
        return declared, ids
    return None, None


def has_terminal_marker(text, err_id):
    """条目正文（标题之后、下一标题之前）必须有「**终态**：例外结案」标注。"""
    inside = False
    for line in text.splitlines():
        match = HEADING_ERR_RE.match(line)
        if match:
            if inside:
                return False
            inside = match.group(1) == err_id
            continue
        if inside and (line.startswith("## ") or line.startswith("### ")):
            return False
        if inside and TERMINAL_MARK_RE.search(line):
            return True
    return False


def parse_mapping(text):
    """从 §二十五 挂载表读行，返回 [(格, 验收项, 条目原文, 收敛状态, 依据)]。"""
    rows = []
    in_section = False
    for line in text.splitlines():
        if line.startswith("## "):
            in_section = bool(MAPPING_HEADING_RE.match(line))
            continue
        if not in_section:
            continue
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        parts = [part.strip() for part in stripped.strip("|").split("|")]
        if len(parts) < 5:
            continue
        if parts[0] == "格" or set(parts[0]) <= set("-: "):
            continue
        rows.append(tuple(parts[:5]))
    return rows


def check(root, gate):
    checklist_path = root / CHECKLIST_REL
    ledger_paths = [root / rel for rel in LEDGER_RELS]
    for path in [checklist_path, *ledger_paths]:
        if not path.is_file():
            print(f"[ERROR] 读不到文件：{path}")
            return 2
    checklist_text = checklist_path.read_text(encoding="utf-8", errors="ignore")
    ledger_text = "\n".join(
        path.read_text(encoding="utf-8", errors="ignore") for path in ledger_paths)

    cells = parse_checklist(checklist_text)
    if not cells:
        print("[ERROR] 清单 §3 解析不到验收格（格式与预期不符）")
        return 2
    declared, unresolved = parse_unresolved(ledger_text)
    if declared is None:
        print("[ERROR] 错账 §十六 第 4 节解析不到「未改 / 未解决」清单")
        return 2
    exc_declared, exceptions = parse_exceptions(ledger_text)
    if exc_declared is None:
        print("[ERROR] 错账 §十六 第 4 节解析不到「例外结案」清单")
        return 2
    headings = {match.group(1) for line in ledger_text.splitlines()
                if (match := HEADING_ERR_RE.match(line))}
    rows = parse_mapping(ledger_text)
    if not rows:
        print("[ERROR] 错账 §二十五 解析不到挂载表（格式与预期不符）")
        return 2

    failures = []
    if len(unresolved) != declared:
        failures.append(
            f"§十六 第 4 节声明未解决 {declared} 条，解析出 {len(unresolved)} 个编号")
    if len(exceptions) != exc_declared:
        failures.append(
            f"§十六 第 4 节声明例外结案 {exc_declared} 条，解析出 {len(exceptions)} 个编号")
    overlap = unresolved & exceptions
    if overlap:
        failures.append(
            f"§十六 第 4 节同一编号同时在未解决与例外结案清单：{'、'.join(sorted(overlap))}")
    for err in sorted(exceptions):
        if err not in headings:
            failures.append(f"例外结案清单引用的条目在账内不存在：{err}")
        elif not has_terminal_marker(ledger_text, err):
            failures.append(f"例外结案条目 {err} 正文缺少「**终态**：例外结案」标注")

    name_to_status = {}
    for status, name in cells:
        name_to_status[name] = status

    seen_cells = {}
    for cell, item, entries_raw, status, _basis in rows:
        if cell in seen_cells:
            failures.append(f"挂载表格编号重复：{cell}")
        seen_cells[cell] = item
        if item not in name_to_status:
            failures.append(f"{cell} 的验收项不在清单 §3：{item}")
            continue
        if name_to_status[item] != "✓":
            failures.append(
                f"{cell}（{item}）在清单里的状态是 {name_to_status[item]}，挂载行已过期")
        if entries_raw == ZERO_TOKEN:
            if status != ZERO_STATUS:
                failures.append(
                    f"{cell} 条目为零条，收敛状态应为「{ZERO_STATUS}」，实为「{status}」")
            continue
        ids = ERR_ID_RE.findall(entries_raw)
        if not ids:
            failures.append(f"{cell} 的相关错账条目既不是零条也不是 ERR 编号：{entries_raw}")
            continue
        missing = [err for err in ids if err not in headings]
        if missing:
            failures.append(f"{cell} 引用的条目在账内不存在：{'、'.join(missing)}")
        if any(err in unresolved for err in ids):
            expected = STATUS_BAD
        elif any(err in exceptions for err in ids):
            expected = STATUS_EXCEPTION
        else:
            expected = STATUS_OK
        if status != expected:
            failures.append(
                f"{cell} 收敛状态写「{status}」，但按 §十六 第 4 节清单应为「{expected}」")

    for status, name in cells:
        if status != "✓":
            continue
        matched = [cell for cell, item in seen_cells.items() if item == name]
        if not matched:
            failures.append(f"已打 ✓ 的格没有挂载行：{name}")
        elif len(matched) > 1:
            failures.append(f"已打 ✓ 的格有多个挂载行：{name}（{'、'.join(matched)}）")

    ok_cells = [name for status, name in cells if status == "✓"]
    if failures:
        for failure in failures:
            print(f"[FAIL] {failure}")
        print(f"[FAIL] 结构校验不通过：{len(failures)} 项")
        return 1

    converged = zero = exception = unconverged = 0
    for _cell, item, entries_raw, status, _basis in rows:
        if name_to_status.get(item) != "✓":
            continue
        if entries_raw == ZERO_TOKEN:
            zero += 1
        elif status == STATUS_OK:
            converged += 1
        elif status == STATUS_EXCEPTION:
            exception += 1
        else:
            unconverged += 1

    print(f"[OK] {len(ok_cells)} 个 ✓ 格全部挂载：已收敛 {converged} ｜ 零条 {zero} ｜ 例外结案 {exception} ｜ 未收敛 {unconverged}")
    print(f"[OK] 未解决清单声明 {declared} 条，解析 {len(unresolved)} 条；"
          f"例外结案声明 {exc_declared} 条，解析 {len(exceptions)} 条，与各格收敛状态一致")

    if not gate:
        return 0
    terminal = [(cell, item, entries_raw) for cell, item, entries_raw, status, _basis in rows
                if name_to_status.get(item) == "✓"
                and entries_raw != ZERO_TOKEN and status == STATUS_EXCEPTION]
    for cell, item, entries_raw in terminal:
        print(f"[gate] 格 {cell}（{item}）相关错账例外结案（终态，不阻断）：{entries_raw}")
    pending = [(cell, item, entries_raw) for cell, item, entries_raw, status, _basis in rows
               if name_to_status.get(item) == "✓"
               and entries_raw != ZERO_TOKEN and status == STATUS_BAD]
    if pending:
        for cell, item, entries_raw in pending:
            print(f"[gate] 格 {cell}（{item}）相关错账未收敛：{entries_raw}")
        print(f"[gate] {len(pending)} 个 ✓ 格有未收敛条目，未过闸门")
        return 1
    print("[gate] 全部 ✓ 格相关错账已收敛、零条或例外结案，过闸门")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="按格挂账检查（G3-1）")
    parser.add_argument("--root", default=str(Path(__file__).resolve().parent.parent),
                        help="仓库根目录（默认：本脚本的上级目录）")
    parser.add_argument("--gate", action="store_true",
                        help="收尾闸门：任一 ✓ 格有未收敛条目即返回退出码 1")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    if not root.is_dir():
        print(f"[ERROR] 根目录不存在：{root}")
        return 2
    return check(root, args.gate)


if __name__ == "__main__":
    sys.exit(main())
