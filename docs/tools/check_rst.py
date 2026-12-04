#!/usr/bin/env python3
"""Static checks for this Sphinx documentation project.

Checks performed:
  * duplicate / malformed ``.. _label:`` targets
  * ``:ref:`` targets that do not exist
  * title underlines shorter than the title text
  * image and figure paths that do not exist
  * ``.rst`` documents missing from every toctree
  * ``list-table`` directives without ``:header-rows:``
  * a few forbidden phrases that must not appear in the user documentation

Usage:
    python tools/check_rst.py [source_dir]

Exit code is 0 when no error is found; warnings do not change the exit code.
"""

from __future__ import annotations

import re
import sys
import unicodedata
from pathlib import Path

LABEL_RE = re.compile(r"^\.\.\s+_([A-Za-z0-9][A-Za-z0-9._-]*):\s*$")
REF_RE = re.compile(r":ref:`([^`]+)`")
IMAGE_RE = re.compile(r"^\s*\.\.\s+(?:image|figure)::\s+(\S+)\s*$")
TOCTREE_ENTRY_RE = re.compile(r"^\s{3,}(\S+)\s*$")
LIST_TABLE_RE = re.compile(r"^\s*\.\.\s+list-table::")
HEADER_ROWS_RE = re.compile(r"^\s+:header-rows:\s*\d+\s*$")
ADORNMENT_CHARS = set("=-^~\"'`#*+")

FORBIDDEN_PHRASES = [
    ("关闭 LCD", "停止外设服务不等于关闭 LCD"),
    ("关闭屏幕", "停止外设服务不等于关闭屏幕"),
    ("额定频率", "24 MHz 只是请求频率，不是额定上限"),
    ("实测 24 MHz", "没有实测 SCLK 数据"),
    ("所有应用", "不能承诺所有桌面应用完整适配"),
    ("任意 Debian", "不能简化为任意 Debian 发行版"),
    ("支持键盘", "当前没有键盘映射功能"),
]

# 教学性否定句（例如“停止外设服务不等于关闭 LCD”）是允许的写法。
FORBIDDEN_EXEMPTIONS = ("不等于", "并不是", "不是", "不得", "不能", "不承诺", "不负责", "不会", "未", "没有")

# A title may be preceded by directives or blank lines; these start a new block.
TITLE_START = set("=-^~\"'`#*+")
MAX_LINE_WIDTH = 200


def iter_rst(source: Path):
    return sorted(p for p in source.rglob("*.rst"))


def collect_labels(paths):
    labels = {}
    for path in paths:
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            match = LABEL_RE.match(line)
            if match:
                labels.setdefault(match.group(1), []).append((path, number))
    return labels


def collect_toctree_entries(paths):
    entries = set()
    for path in paths:
        lines = path.read_text(encoding="utf-8").splitlines()
        for index, line in enumerate(lines):
            if line.strip().startswith(".. toctree::"):
                block_indent = None
                for candidate in lines[index + 1 :]:
                    if not candidate.strip():
                        continue
                    indent = len(candidate) - len(candidate.lstrip())
                    if block_indent is None:
                        block_indent = indent
                        continue
                    if indent < block_indent:
                        break
                    stripped = candidate.strip()
                    if stripped.startswith(":") or stripped.startswith(".."):
                        continue
                    match = TOCTREE_ENTRY_RE.match(candidate)
                    if match and indent >= 3:
                        entries.add(Path(match.group(1)).name)
    return entries


def display_width(text):
    """Column width: CJK characters take two columns, ASCII one."""
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


def check_title_underlines(path, lines, problems):
    for index in range(len(lines) - 1):
        title = lines[index]
        underline = lines[index + 1]
        if not title.strip() or not underline.strip():
            continue
        if set(underline.strip()) == set() or len(underline.strip()) < 2:
            continue
        char = underline.strip()[0]
        if char not in ADORNMENT_CHARS or set(underline.strip()) != {char}:
            continue
        if len(title) - len(title.lstrip()) > 0 and title.lstrip().startswith(("..", ":", "*", "-")):
            continue
        if title.startswith(char * 3):
            continue
        # A transition or overline has a blank or missing line above the title.
        if index > 0 and lines[index - 1].strip():
            continue
        visible = title.strip()
        needed = display_width(title.rstrip())
        if display_width(underline.strip()) < needed:
            problems.append(
                (
                    path,
                    index + 1,
                    f"标题下划线过短：{visible[:40]!r} 显示宽度 {needed}，"
                    f"下划线只有 {display_width(underline.strip())}"
                )
            )


def check_file(path, labels, problems, warnings):
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()

    check_title_underlines(path, lines, problems)

    for number, line in enumerate(lines, 1):
        if len(line) > MAX_LINE_WIDTH:
            warnings.append((path, number, f"行过长（{len(line)} 字符），建议折行"))

        if line.lstrip().startswith(".. ") and line.strip().endswith("::") and "code-block" not in line:
            pass

        for phrase, reason in FORBIDDEN_PHRASES:
            if phrase not in line:
                continue
            if any(word in line for word in FORBIDDEN_EXEMPTIONS):
                continue
            problems.append((path, number, f"出现禁用表述 {phrase!r}：{reason}"))

    for match in REF_RE.finditer(text):
        target = match.group(1)
        if "<" in target and target.endswith(">"):
            target = target[target.rindex("<") + 1 : -1]
        target = target.strip()
        if target not in labels:
            line_no = text[: match.start()].count("\n") + 1
            problems.append((path, line_no, f":ref: 指向未定义的标签 {target!r}"))

    for number, line in enumerate(lines, 1):
        match = IMAGE_RE.match(line)
        if not match:
            continue
        raw = match.group(1)
        if raw.startswith(("http://", "https://")):
            continue
        target = Path(raw)
        resolved = (path.parent / target) if not raw.startswith("/") else (SOURCE_ROOT / raw.lstrip("/"))
        if not resolved.exists():
            problems.append((path, number, f"图片不存在：{raw}"))

    for index, line in enumerate(lines):
        if not LIST_TABLE_RE.match(line):
            continue
        window = lines[index + 1 : index + 8]
        if not any(HEADER_ROWS_RE.match(item) for item in window):
            warnings.append((path, index + 1, "list-table 缺少 :header-rows:"))


def main(argv):
    global SOURCE_ROOT
    source = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parent.parent / "source"
    source = source.resolve()
    SOURCE_ROOT = source
    if not source.is_dir():
        print(f"source directory not found: {source}")
        return 2

    paths = iter_rst(source)
    problems = []
    warnings = []

    labels = collect_labels(paths)
    for label, where in labels.items():
        if len(where) > 1:
            for path, number in where:
                problems.append((path, number, f"标签重复定义 {label!r}（共 {len(where)} 处）"))

    toctree_entries = collect_toctree_entries(paths)
    for path in paths:
        if path.name == "index.rst":
            continue
        if path.stem not in toctree_entries and path.name not in toctree_entries:
            problems.append((path, 1, "文档未出现在任何 toctree 中"))

    for path in paths:
        check_file(path, labels, problems, warnings)

    for path, number, message in sorted(set(problems)):
        print(f"ERROR {path.relative_to(source)}:{number}: {message}")
    for path, number, message in sorted(set(warnings)):
        print(f"WARN  {path.relative_to(source)}:{number}: {message}")

    total_lines = sum(len(path.read_text(encoding="utf-8").splitlines()) for path in paths)
    todo_count = sum(
        len([line for line in path.read_text(encoding="utf-8").splitlines() if line.startswith(".. TODO")])
        for path in paths
    )
    print(
        f"\n{len(paths)} 个文档，合计 {total_lines} 行，{len(labels)} 个标签，"
        f"{todo_count} 条 TODO 注释，{len(problems)} 个错误，{len(warnings)} 个警告"
    )
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
