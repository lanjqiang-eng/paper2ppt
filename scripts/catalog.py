"""Portable library records, topic pages and links. No model or network required."""
import hashlib
import json
import os
import re
import sqlite3
import tempfile
import unicodedata
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote

from reading_list import record_many
from workflow import safe_part

ROOT = "文献库"
RECEIPT = ".paper2ppt.json"
BEGIN = "<!-- paper2ppt:begin -->"
END = "<!-- paper2ppt:end -->"


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def atomic(path, text):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as tmp:
        tmp.write(text)
    try:
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def save(path, value):
    atomic(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


@contextmanager
def locked(directory):
    # An interrupted OS process releases its SQLite write lock automatically.
    target = directory / ".paper2ppt.lock"
    if target.is_symlink():
        raise ValueError(f"Unexpected lock link: {target}")
    db = sqlite3.connect(target, timeout=5)
    try:
        db.execute("BEGIN IMMEDIATE")
        yield
    finally:
        db.close()


def within(root, *parts):
    path = root.joinpath(*parts)
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"Path escapes selected folder: {path}")
    return path


def topic_path(name):
    if not isinstance(name, str) or not name or len(name.split("/")) > 5:
        raise ValueError("Expected a main topic and optional subtopics")
    for part in name.split("/"):
        safe_part(part)
        if len(part) > 40 or any(c in part for c in "#[]^"):
            raise ValueError(f"Invalid topic: {name}")
    return name


def component(text, length):
    clean = unicodedata.normalize("NFC", text)
    clean = re.sub(r'[\s<>:"/\\|?*\x00-\x1f#%\[\]^]+', "-", clean).strip(".-")
    clean = clean[:length].rstrip(".-")
    if not clean:
        raise ValueError("Empty filename field")
    return clean


def describe(data, source, topics):
    meta = dict(data["bibliography"])
    for key in ("first_author", "title", "journal", "year"):
        if not str(meta.get(key) or "").strip():
            raise ValueError(f"Missing bibliography.{key}")
        meta[key] = " ".join(str(meta[key]).split())
    if not re.fullmatch(r"\d{4}|年份待核实", meta["year"]):
        raise ValueError("Use a four-digit publication year or 年份待核实")
    doi = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "",
                 (meta.get("doi") or "").strip().lower())
    if doi and not re.fullmatch(r"10\.\d{4,9}/[^\s<>|]+", doi):
        raise ValueError("Invalid DOI")
    meta["doi"] = doi
    identity = doi or " ".join(meta[k] for k in ("title", "year", "first_author")).casefold()
    uid = hashlib.sha256(identity.encode()).hexdigest()
    author = component(meta.get("family_name") or meta["first_author"], 24)
    title = component(data.get("short_title") or meta["title"], 48)
    name = f"{author}_{meta['year']}_{title}_{uid[:8]}"
    main = topic_path(data["topic"])
    related = data.get("related_topics", [])
    if not isinstance(related, list):
        raise ValueError("related_topics needs a list")
    paths = list(dict.fromkeys([main] + [topic_path(t) for t in related]))
    if set(paths) - set(topics):
        raise ValueError("Add new topic paths to topics.json before filing")
    tags = data.get("tags", [])
    if not isinstance(tags, list) or not all(re.fullmatch(r"[\w/-]+", tag) for tag in tags):
        raise ValueError("Use an array of tags without spaces or #")
    takeaway = " ".join(data["takeaway"].split())
    if not takeaway or not data["model"].strip():
        raise ValueError("Missing takeaway or model")
    return dict(uid=uid, name=name, source=source, bibliography=meta, topic=main,
                related_topics=paths[1:], tags=tags, model=data["model"], takeaway=takeaway,
                inputs=data["inputs"], coverage=data["coverage"])


def link(page, target, title):
    relative = Path(os.path.relpath(target, page.parent)).as_posix()
    label = re.sub(r"[\[\]\n\r]", " ", title)
    return f"[{label}]({quote(relative, safe='/')})"


def note_header(entry):
    meta = entry["bibliography"]
    fields = {"paper_id": entry["uid"], **meta, "topic": entry["topic"],
              "model": entry["model"], "related_topics": entry["related_topics"],
              "status": "已归档", "tags": list(dict.fromkeys(
                  ["paper2ppt", "论文精读", "状态/已归档", *entry["tags"]]))}
    lines = [f"{key}: {json.dumps(v, ensure_ascii=False)}" for key, v in fields.items()]
    return "---\n" + "\n".join(lines) + "\n---\n\n"


def catalog(root):
    entries = {}
    if not root.exists():
        return entries
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith(".") and not (Path(base) / d).is_symlink()]
        if RECEIPT not in files:
            continue
        dirs.clear()
        folder = Path(base)
        info = read(within(folder, RECEIPT))
        if info["name"] != folder.name or info["uid"] in entries:
            raise ValueError(f"Conflicting library record: {folder}")
        info["folder"] = folder
        entries[info["uid"]] = info
    return entries


def check_entry(entry):
    folder = entry["folder"]
    for file in entry["files"]:
        if not within(folder, file).is_file():
            raise ValueError(f"Missing archived file: {folder / file}. Restore or review this entry.")
    return folder


def managed(path, heading, body):
    section = BEGIN + "\n\n" + body.strip() + "\n\n" + END
    if path.exists():
        old = path.read_text(encoding="utf-8")
        if old.count(BEGIN) != 1 or old.count(END) != 1 or old.index(BEGIN) > old.index(END):
            raise ValueError(f"Protected existing note: {path}")
        new = old.split(BEGIN)[0] + section + old.split(END)[1]
        if old == new:
            return
    else:
        new = f"# {heading}\n\n{section}\n"
    atomic(path, new)


def ris(entry):
    meta = entry["bibliography"]
    fields = [("TY", "JOUR"), ("TI", meta["title"])]
    for author in meta.get("authors") or [meta["first_author"]]:
        fields.append(("AU", " ".join(author.split())))
    fields.extend([("JO", meta["journal"]), ("PY", meta["year"]), ("DO", meta["doi"])])
    fields.extend(("KW", t) for t in [entry["topic"], *entry["tags"]])
    return "".join(f"{key}  - {val}\n" for key, val in fields if val) + "ER  - \n\n"


def rebuild(vault, entries, updates=None):
    """Call with the vault lock held. Regenerate only managed Markdown sections."""
    root = within(vault, ROOT)
    root.mkdir(exist_ok=True)
    records = sorted(entries.values(), key=lambda r: r["name"].casefold())
    records.sort(key=lambda r: r["bibliography"]["year"], reverse=True)
    groups = defaultdict(list)
    children = defaultdict(set)
    for item in records:
        check_entry(item)
        seen = set()
        for t in [item["topic"], *item["related_topics"]]:
            parent = ""
            for part in topic_path(t).split("/"):
                sub = f"{parent}/{part}".lstrip("/")
                children[parent].add(sub)
                if sub not in seen:
                    groups[sub].append(item)
                    seen.add(sub)
                parent = sub
    home = within(root, "文献索引.md")

    def topic_page(path):
        return within(root, path, "专题索引.md")

    def menu(page, group):
        return "\n".join("- " + link(page, topic_page(t), t.split("/")[-1])
                         + f" · {len(groups[t])} 篇" for t in sorted(children[group]))

    def citation(page, item):
        meta = item["bibliography"]
        name = item["name"]
        target = item["folder"] / f"{name}.md"
        return link(page, target, f"{meta['first_author']}（{meta['year']}）")

    summary_path = within(root, ".paper2ppt-overviews.json")
    summaries = read(summary_path) if summary_path.exists() else {}
    if updates is not None:
        if not isinstance(updates, dict) or set(updates) - set(groups):
            raise ValueError("Supply a JSON object keyed by existing topic paths")
        summaries.update(updates)
    rendered = {}
    for path, paragraph in summaries.items():
        if path not in groups or not paragraph:
            continue
        eligible = {item["source"]: item for item in groups[path]}
        citations = re.findall(r"\{cite:([^}]+)\}", paragraph)
        if not citations or set(citations) - set(eligible) or BEGIN in paragraph or END in paragraph:
            raise ValueError(f"Expected citations to papers in {path}")
        rendered[path] = re.sub(r"\{cite:([^}]+)\}", lambda m: citation(
            topic_page(path), eligible[m[1]]), paragraph)
    if updates is not None:
        save(summary_path, summaries)
    for path, papers in groups.items():
        page = topic_page(path)
        page.parent.mkdir(parents=True, exist_ok=True)
        lines = [link(page, home, "文献索引") + f" · 共 {len(papers)} 篇"]
        if children[path]:
            lines.extend(["## 细分方向", menu(page, path)])
        lines.append("## 研究概览")
        if path in rendered:
            lines.append(rendered[path])
        else:
            lines.append(" ".join(f"{citation(page, item)}　{item['takeaway']}" for item in papers[:4]))
        lines.append("## 相关文献")
        for item in papers:
            main = item["topic"]
            relation = "主分类" if main == path else link(page, topic_page(main), main)
            lines.append(f"- {citation(page, item)}　{item['bibliography']['title']} · {relation}")
        managed(page, path, "\n\n".join(lines))
    export = within(root, "文献题录.ris")
    if export.exists() and not (root / ".paper2ppt-ris").is_file():
        raise ValueError(f"Protected existing RIS: {export}")
    within(root, ".paper2ppt-ris").touch()
    atomic(export, "".join(ris(item) for item in records))
    top = [f"已归档 **{len(records)} 篇** · " + link(home, export, "导出 RIS 题录"),
           "## 主题", menu(home, ""), "## 全部论文"]
    for item in records:
        meta = item["bibliography"]
        top.append(f"- {citation(home, item)}　{meta['title']} · {meta['journal']} · "
                   + link(home, topic_page(item["topic"]), item["topic"]))
    managed(home, "文献索引", "\n\n".join(top))
    record_many([r["bibliography"] for r in records], vault)
