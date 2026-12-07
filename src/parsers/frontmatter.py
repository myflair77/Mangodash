"""YAML frontmatter, Markdown table, link parsing, and safe targeted editing utilities."""
from __future__ import annotations

import re
import urllib.parse
from pathlib import Path
from typing import Any

import yaml

FM_PATTERN = re.compile(r"\A\ufeff?---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)
MD_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
WIKI_LINK_RE = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]")
CHECKBOX_RE = re.compile(r"^([ \t]*[-*][ \t]+\[)([ xX])(\][ \t]+)(.*)$")


def split_frontmatter(text: str) -> tuple[dict[str, Any], str, int]:
    """Return (frontmatter_dict, body_text, body_start_line_1based)."""
    match = FM_PATTERN.match(text)
    if not match:
        return {}, text, 1
    raw_yaml = match.group(1)
    body = text[match.end() :]
    body_start_line = text[: match.end()].count("\n") + 1
    try:
        parsed = yaml.safe_load(raw_yaml)
        if not isinstance(parsed, dict):
            parsed = {}
    except Exception:
        parsed = _fallback_parse_yaml(raw_yaml)
    return parsed, body, body_start_line


def _fallback_parse_yaml(raw_yaml: str) -> dict[str, Any]:
    """Resilient line-by-line fallback when a note has minor YAML quoting glitches."""
    result: dict[str, Any] = {}
    for line in raw_yaml.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        k, v = line.split(":", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if v.startswith("[") and v.endswith("]"):
            items = [i.strip().strip('"').strip("'") for i in v[1:-1].split(",") if i.strip()]
            result[k] = items
        else:
            result[k] = v
    return result


def update_yaml_field_safely(file_path: Path, key: str, new_value: str) -> bool:
    """Update a single YAML frontmatter key in-place without disturbing comments or body."""
    text = file_path.read_text(encoding="utf-8")
    match = FM_PATTERN.match(text)
    escaped = new_value.replace('"', '\\"')
    formatted = f'{key}: "{escaped}"'

    if not match:
        new_text = f"---\n{formatted}\n---\n\n{text}"
        file_path.write_text(new_text, encoding="utf-8")
        return True

    raw_yaml = match.group(1)
    lines = raw_yaml.splitlines()
    key_re = re.compile(rf"^({re.escape(key)}\s*:)(.*)$")
    replaced = False
    for idx, line in enumerate(lines):
        m = key_re.match(line)
        if m:
            # Preserve inline comment if present
            comment = ""
            rest = m.group(2)
            if " #" in rest:
                comment = "  #" + rest.split(" #", 1)[1]
            lines[idx] = f'{formatted}{comment}'
            replaced = True
            break
    if not replaced:
        lines.append(formatted)

    newline = "\r\n" if "\r\n" in text[:200] else "\n"
    new_fm = f"---{newline}{newline.join(lines)}{newline}---{newline}"
    new_text = new_fm + text[match.end() :]
    file_path.write_text(new_text, encoding="utf-8")
    return True


def toggle_checkbox_at_line(file_path: Path, line_no_1based: int) -> bool | None:
    """Toggle a Markdown checkbox at the exact 1-based line number. Returns new done state."""
    text = file_path.read_text(encoding="utf-8")
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines()
    idx = line_no_1based - 1
    if idx < 0 or idx >= len(lines):
        return None
    m = CHECKBOX_RE.match(lines[idx])
    if not m:
        return None
    currently_done = m.group(2).lower() == "x"
    new_mark = " " if currently_done else "x"
    lines[idx] = f"{m.group(1)}{new_mark}{m.group(3)}{m.group(4)}"
    trailing = newline if text.endswith(("\n", "\r\n")) else ""
    file_path.write_text(newline.join(lines) + trailing, encoding="utf-8")
    return not currently_done


def normalize_local_path(raw: str) -> str:
    """Convert file:/// URI or angle-bracket path to a clean Windows/local path or URL."""
    s = raw.strip()
    if s.startswith("<") and s.endswith(">"):
        s = s[1:-1].strip()
    if s.lower().startswith("http://") or s.lower().startswith("https://"):
        return s
    if s.lower().startswith("file:///"):
        decoded = urllib.parse.unquote(s[8:])
        return decoded.replace("/", "\\")
    if s.lower().startswith("file://"):
        decoded = urllib.parse.unquote(s[7:])
        return decoded.replace("/", "\\")
    return s


def extract_links(text: str) -> list[dict[str, str]]:
    """Extract Markdown and Obsidian wikilinks from a text snippet."""
    links: list[dict[str, str]] = []
    for label, target in MD_LINK_RE.findall(text):
        links.append(
            {
                "label": label.strip(),
                "raw_target": target.strip(),
                "target": normalize_local_path(target),
                "kind": "url" if target.strip().lower().startswith(("http://", "https://")) else "path",
            }
        )
    for target, alias in WIKI_LINK_RE.findall(text):
        links.append(
            {
                "label": (alias or target).strip(),
                "raw_target": target.strip(),
                "target": target.strip(),
                "kind": "wiki",
            }
        )
    return links


def strip_md_inline(text: str) -> str:
    """Strip Markdown links/code/bold for clean display text."""
    s = MD_LINK_RE.sub(r"\1", text)
    s = WIKI_LINK_RE.sub(lambda m: m.group(2) or m.group(1), s)
    s = s.replace("**", "").replace("`", "").strip()
    return s


def parse_markdown_tables(markdown_text: str) -> list[dict[str, Any]]:
    """Extract all GFM tables from a Markdown block."""
    lines = markdown_text.splitlines()
    tables: list[dict[str, Any]] = []
    i = 0
    while i < len(lines) - 1:
        line = lines[i].strip()
        next_line = lines[i + 1].strip()
        if "|" in line and re.match(r"^\|?[\s:\-|\t]+\|?$", next_line) and "-" in next_line:
            headers = _split_table_row(line)
            rows: list[dict[str, Any]] = []
            j = i + 2
            while j < len(lines):
                row_line = lines[j].strip()
                if not row_line or "|" not in row_line:
                    break
                cells = _split_table_row(row_line)
                # Pad/trim cells to header length
                while len(cells) < len(headers):
                    cells.append("")
                row_obj: dict[str, Any] = {}
                for h, c in zip(headers, cells):
                    row_obj[h] = c
                rows.append(row_obj)
                j += 1
            tables.append({"headers": headers, "rows": rows, "start_line": i + 1})
            i = j
            continue
        i += 1
    return tables


def _split_table_row(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    # Split on unescaped pipes
    parts = re.split(r"(?<!\\)\|", s)
    return [p.replace("\\|", "|").strip() for p in parts]


def split_h2_sections(body: str) -> list[dict[str, Any]]:
    """Split Markdown body into ordered H2 (## ) sections."""
    sections: list[dict[str, Any]] = []
    current_title = ""
    current_lines: list[str] = []
    start_line = 1

    for idx, line in enumerate(body.splitlines(), start=1):
        if line.startswith("## "):
            if current_title or current_lines:
                sections.append(
                    {
                        "title": current_title,
                        "content": "\n".join(current_lines).strip(),
                        "start_line": start_line,
                    }
                )
            current_title = line[3:].strip()
            current_lines = []
            start_line = idx
        else:
            current_lines.append(line)

    if current_title or current_lines:
        sections.append(
            {
                "title": current_title,
                "content": "\n".join(current_lines).strip(),
                "start_line": start_line,
            }
        )
    return sections
