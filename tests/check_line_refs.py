# -*- coding: utf-8 -*-
"""行号引用检查（仅警告，不阻断）。

扫描 Markdown 中形如 ``文件.md:123`` 或「见某文件第 123 行」的跨文件行号引用，检查：
  1. 目标文件是否存在；
  2. 目标行号是否超出该文件总行数。

发现问题只打印警告，**始终 exit 0**；输出里会明确写「仅警告，不阻断」。
支持 --root 指定仓库根目录，便于在临时副本中自测。

用法：
    python tests/check_line_refs.py
    python tests/check_line_refs.py --root D:/tmp/repo_copy
"""
import argparse
import re
import sys
from pathlib import Path

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "待确认-删除"}
EXT = r"md|markdown|json|jsonl|py|yml|yaml|txt|csv|tsv|html|css|ts|tsx|js|jsx|toml|ini|cfg|bat|ps1|sh"
NAME = r"[A-Za-z0-9_\-.\u4e00-\u9fff]+"
PATH_PAT = rf"(?:{NAME}/)*{NAME}\.(?:{EXT})"

COLON_REF = re.compile(rf"({PATH_PAT}):(\d+)")
LINE_REF = re.compile(rf"({PATH_PAT})[^\n]{{0,12}}?第\s*(\d+)\s*行")


def iter_markdown(root):
    for path in sorted(root.rglob("*.md")):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        yield path


def count_lines(path):
    try:
        return len(path.read_text(encoding="utf-8", errors="ignore").splitlines())
    except OSError:
        return None


def build_name_index(root):
    """文件名 -> 路径列表，用于解析只写了文件名的引用（如 Overview.tsx）。"""
    index = {}
    for path in root.rglob("*"):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.is_file():
            index.setdefault(path.name, []).append(path)
    return index


def resolve(root, md_path, target, name_index):
    """目标路径先按仓库根解析，再按引用所在目录解析；都不中时按文件名唯一匹配。"""
    cleaned = target.replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    if cleaned.startswith("../"):
        candidates = [(md_path.parent / cleaned).resolve(), (root / cleaned).resolve()]
    else:
        candidates = [(root / cleaned).resolve(), (md_path.parent / cleaned).resolve()]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    # 只写文件名的引用：按 basename 匹配，多个同名时取路径最短的一个
    matches = name_index.get(Path(cleaned).name, [])
    if matches:
        return sorted(matches, key=lambda p: len(p.parts))[0]
    return None


def collect_refs(line):
    """返回本行命中的 (目标路径, 行号) 列表。"""
    refs = []
    for match in COLON_REF.finditer(line):
        start = match.start(1)
        # 排除 URL（http://host/a.md:12）与盘符；只认前面不是 scheme 分隔符的引用
        prefix = line[max(0, start - 12):start]
        if "://" in prefix or re.search(r"[A-Za-z]:$", prefix):
            continue
        refs.append((match.group(1), int(match.group(2))))
    for match in LINE_REF.finditer(line):
        refs.append((match.group(1), int(match.group(2))))
    return refs


def main(argv=None):
    parser = argparse.ArgumentParser(description="行号引用检查（仅警告，不阻断）")
    parser.add_argument("--root", default=str(Path(__file__).resolve().parent.parent),
                        help="仓库根目录（默认：本脚本的上级目录）")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()

    if not root.is_dir():
        print(f"[警告] 根目录不存在：{root}（仅警告，不阻断）")
        return 0

    md_files = list(iter_markdown(root))
    name_index = build_name_index(root)
    checked = 0
    suspicious = []
    for md_path in md_files:
        try:
            lines = md_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError as exc:
            suspicious.append((md_path, 0, f"读取失败：{exc}"))
            continue
        for lineno, line in enumerate(lines, 1):
            for target, target_line in collect_refs(line):
                checked += 1
                resolved = resolve(root, md_path, target, name_index)
                if resolved is None:
                    suspicious.append((md_path, lineno, f"目标文件不存在：{target}"))
                    continue
                total = count_lines(resolved)
                if total is None:
                    suspicious.append((md_path, lineno, f"目标文件无法读取：{target}"))
                elif target_line > total:
                    suspicious.append(
                        (md_path, lineno,
                         f"行号越界：{target}:{target_line}（该文件共 {total} 行）"))

    print(f"扫描 {len(md_files)} 个 Markdown 文件，识别跨文件行号引用 {checked} 处。")
    if suspicious:
        print(f"\n== 疑似失效 {len(suspicious)} 处 ==")
        for md_path, lineno, why in suspicious:
            try:
                rel = md_path.relative_to(root)
            except ValueError:
                rel = md_path
            print(f"  {rel}:{lineno}  {why}")
    else:
        print("未发现疑似失效的行号引用。")
    print("\n（仅警告，不阻断：本脚本始终 exit 0）")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # 只警告，不阻断
        print(f"[警告] 行号引用检查自身出错：{exc}（仅警告，不阻断）")
        sys.exit(0)
