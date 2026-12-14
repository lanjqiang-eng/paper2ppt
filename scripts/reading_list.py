"""Maintain the portable, per-library Markdown reading list."""
import html
import os
import sqlite3
import tempfile
from pathlib import Path

NAME = "论文阅读清单.md"
HEADER = "| 论文题名 | 第一作者 | 期刊或来源 | 年份 |"
MARK = "<!-- paper2ppt-reading-list-v1 -->"


def directory(vault=None):
    return Path(vault or os.environ.get("PAPER2PPT_VAULT") or
                os.environ.get("PAPER2PPT_LIBRARY") or Path.home() / ".paper2ppt").expanduser()


def cell(value):
    return html.escape(" ".join(str(value or "待核实").split()), quote=False).replace("|", "&#124;")


def row(meta):
    title = cell(meta["title"])
    if title == "待核实":
        raise ValueError("Missing paper title")
    fields = [title] + [cell(meta.get(key)) for key in ("first_author", "journal", "year")]
    doi = str(meta.get("doi") or "").strip().lower().removeprefix("https://doi.org/")
    if doi and any(c.isspace() or c in '<>|' for c in doi):
        raise ValueError("Invalid DOI")
    return fields, doi


def record(meta, root):
    return record_many([meta], root)


def record_many(papers, root):
    root.mkdir(parents=True, exist_ok=True)
    output = root / NAME
    # Serialize read-modify-write across simultaneous desktop jobs on Windows and Unix.
    lock = sqlite3.connect(root / ".paper2ppt-reading.lock", timeout=30)
    try:
        lock.execute("BEGIN IMMEDIATE")
        rows = []
        if output.exists():
            lines = output.read_text(encoding="utf-8").splitlines()
            if MARK not in lines or HEADER not in lines:
                raise ValueError(f"Unrecognized reading list: {output}")
            for line in lines[lines.index(HEADER) + 2:]:
                if not line.strip():
                    continue
                data, _, key = line.rstrip().removesuffix("|").rstrip().partition(" <!-- doi=")
                values = [v.strip() for v in data.strip().strip("|").split("|")]
                if len(values) != 4:
                    raise ValueError(f"Unexpected reading list row: {line}")
                rows.append((values, key.removesuffix(" -->")))
        by_doi = {key: i for i, (_, key) in enumerate(rows) if key}
        by_title = {(v[0].casefold(), v[3]): i for i, (v, _) in enumerate(rows)}
        for meta in papers:
            fields, doi = row(meta)
            title, year = fields[0].casefold(), fields[3]
            i = by_doi.get(doi)
            if i is None:
                i = by_title.get((title, year), by_title.get((title, "待核实")))
                if i is not None and doi and rows[i][1] and rows[i][1] != doi:
                    i = None
            if i is None:
                i = len(rows)
                rows.append((fields, doi))
            else:
                old, key = rows[i]
                by_title.pop((old[0].casefold(), old[3]), None)
                rows[i] = ([a if a != "待核实" else b for a, b in zip(fields, old)], doi or key)
            by_title[(title, rows[i][0][3])] = i
            if doi:
                by_doi[doi] = i
        rows.sort(key=lambda pair: (-(int(pair[0][3]) if pair[0][3].isdigit() else 0), pair[0][1].casefold(), pair[0][0]))
        lines = ["# 论文阅读清单", "", MARK, "", f"已生成精读材料的文献共 **{len(rows)} 篇**。", "",
                 HEADER, "| --- | --- | --- | --- |"]
        for values, key in rows:
            # Keep the DOI invisible alongside the year.
            lines.append("| " + " | ".join(values) + (" <!-- doi=" + key + " -->" if key else "") + " |")
        with tempfile.NamedTemporaryFile(dir=root, delete=False, mode="w", encoding="utf-8") as tmp:
            tmp.write("\n".join(lines) + "\n")
        try:
            os.replace(tmp.name, output)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
    finally:
        lock.close()
    return output
