"""Scan one PDF or an entire folder, obtain reviewed paper records and resume filing."""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

from catalog import (ROOT, RECEIPT, catalog, check_entry, describe, link, locked,
                     note_header, read, rebuild, save, topic_path, within)
from masters import MIN_PPI, prepare_art, sha
from paper2ppt import build, environment, inspect_pdf
from workflow import inventory, safe_part
from reading_list import record_many

TOPICS = Path(__file__).resolve().parents[1] / "references" / "topics.json"
EXTRA = {".xls", ".xlsx", ".docx", ".zip", ".csv", ".xml", ".tsv"}
SUPPLEMENT = re.compile(r"suppl(?:ement)?|supporting[ _-]*info|moesm\d+|附[件图表]|补充|"
                        r"(?:^|[\W_])(?:si|esm|mmc\d+|s\d+)(?:[\W_]|$)", re.I)


def destination(args):
    if args.ppt_only:
        return "ppt", args.job / "PPT"
    if args.portable:
        return "portable", args.job / "Obsidian"
    selected = args.vault or os.getenv("PAPER2PPT_VAULT")
    if not selected:
        raise ValueError("请先选择 Obsidian 库根目录 --vault，或明确选择 --portable / --ppt-only")
    vault = Path(selected).expanduser().resolve(strict=True)
    if not vault.is_dir():
        raise ValueError("请选择已有的 Obsidian 库根目录")
    with tempfile.TemporaryFile(dir=vault):
        pass
    return "vault", vault


def files_in(source):
    if source.is_file():
        if source.suffix.lower() != ".pdf":
            raise ValueError("Expected a PDF or a folder")
        yield source
        return

    def failed(error):
        raise error

    for folder, dirs, files in os.walk(source, onerror=failed):
        dirs[:] = sorted(d for d in dirs if not (Path(folder) / d).is_symlink())
        for name in sorted(files):
            file = Path(folder) / name
            if not file.is_symlink() and file.suffix.lower() in EXTRA | {".pdf"}:
                yield file


def scan(args):
    mode, dest = destination(args)
    source = args.source.expanduser().resolve(strict=True)
    job = args.job
    if source.is_dir() and (job.is_relative_to(source) or dest.is_relative_to(source)):
        raise ValueError("Choose a job and vault outside the input folder to avoid scanning outputs")
    if mode == "vault" and (job == dest or source.is_relative_to(dest / ROOT)
                            or job.is_relative_to(dest / ROOT)):
        raise ValueError("Separate input, working directory and managed library")
    config = dict(source=str(source), mode=mode, destination=str(dest))
    if job.exists() and any(job.iterdir()) and not (job / "job.json").is_file():
        raise ValueError("Select an empty working directory")
    job.mkdir(parents=True, exist_ok=True)
    with locked(job):
        if (job / "job.json").exists() and read(job / "job.json") != config:
            raise ValueError("Use the original input, mode and destination or choose a fresh job")
        save(job / "job.json", config)
        if not (job / "topics.json").exists():
            shutil.copyfile(args.topics or TOPICS, job / "topics.json")
        old = read(job / "queue.json") if (job / "queue.json").exists() else {}
        rows = {}
        duplicates = []
        dois = {}
        for path in files_in(source):
            info = inventory([path])[0]
            uid = info.get("sha256", str(len(rows)))[:16]
            if uid in rows:
                if info["sha256"] != rows[uid]["sha256"]:
                    raise ValueError("Input key collision")
                duplicates.append({"file": str(path), "same_as": uid})
                continue
            role = "primary"
            if "error" in info:
                role = "error"
            elif info.get("attachment") or SUPPLEMENT.search(path.stem) or not info.get("first_page", "").strip():
                role = "review"
            elif re.match(r"^\s*(?:supplementary|supporting information|补充材料)", info["first_page"], re.I):
                role = "review"
            for doi in info.get("doi_candidates", [])[:1]:
                if doi.casefold() in dois:
                    info["check_against"] = dois[doi.casefold()]
                    role = "review"
                elif role == "primary":
                    dois[doi.casefold()] = uid
            previous = old.get(uid, {})
            if role != "error" and previous.get("decision"):
                role = previous["role"]
                info["decision"] = previous["decision"]
            info["role"] = role
            info["first_page"] = info.get("first_page", "")[:650]
            rows[uid] = info
        for row in rows.values():
            if row["role"] == "supplement" and rows.get(row["decision"], {}).get("role") != "primary":
                row["role"] = "review"
                row.pop("decision")
        save(job / "queue.json", rows)
        save(job / "duplicates.json", duplicates)
        return report(job, rows)


def route(args, rows):
    if args.attach and (args.attach in args.ids or rows[args.attach]["role"] != "primary"):
        raise ValueError("Attach only to a separate primary PDF")
    for key in args.ids:
        row = rows[key]
        if row["role"] == "error":
            raise ValueError("Fix unreadable inputs and rescan")
        if any(r["role"] == "supplement" and r["decision"] == key for r in rows.values()):
            raise ValueError("Reassign this paper's attachments first")
        if args.attach:
            row.update(role="supplement", decision=args.attach)
        elif args.exclude:
            row.update(role="excluded", decision=args.exclude)
        elif Path(row["file"]).suffix.lower() == ".pdf":
            row.update(role="primary", decision="primary")
        else:
            raise ValueError("Expected a primary PDF")
    save(args.job / "queue.json", rows)
    return report(args.job, rows)


def group_attachments(rows):
    for row in rows.values():
        row.pop("supplements", None)
    for key, row in rows.items():
        if row["role"] == "supplement":
            rows[row["decision"]].setdefault("supplements", []).append(key)


def group(rows, key):
    if rows[key]["role"] != "primary":
        raise ValueError("Select a primary PDF")
    return {"main": key, **{k: k for k in rows[key].get("supplements", [])}}


def state(job, key, rows):
    work = job / "papers" / key
    result = work / "status.json"
    if result.exists():
        status = read(result)
        if status.get("inputs") == group(rows, key):
            if status.get("done") and not Path(status["output"]).is_dir():
                return {"status": "成品目录缺失"}
            return status
        return {"status": "材料变化待核对"}
    return {"status": "待构建" if (work / "register.json").exists() else "待精读"}


def report(job, rows):
    group_attachments(rows)
    tasks = []
    for key, row in rows.items():
        task = dict(id=key, file=row["file"], title=row.get("title"), role=row["role"])
        if row["role"] == "primary":
            task.update(state(job, key, rows))
        else:
            task.update(status={"review": "待分拣", "excluded": "已排除", "error": "读取失败",
                                "supplement": "已配对"}[row["role"]], detail=row.get("decision") or row.get("error"))
        tasks.append(task)
    duplicates = read(job / "duplicates.json")
    save(job / "tasks.json", tasks)
    return {"unique": len(rows), "duplicates": len(duplicates),
            "counts": dict(Counter(t["status"] for t in tasks)), "tasks": str(job / "tasks.json")}


def prepare(job, rows, key):
    work = job / "papers" / key
    inputs = group(rows, key)
    work.mkdir(parents=True, exist_ok=True)
    sources = {}
    for alias, uid in inputs.items():
        source = Path(rows[uid]["file"])
        if sha(source) != rows[uid]["sha256"]:
            raise ValueError(f"Source changed: {source}. Rescan before reading.")
        sources[alias] = source
        scan_file = work / f"{uid}.json"
        if source.suffix.lower() == ".pdf" and not scan_file.exists():
            with tempfile.TemporaryDirectory(dir=work) as tmp:
                draft = Path(tmp) / "pages.json"
                inspect_pdf(source, draft)
                draft.replace(scan_file)
    topics = read(job / "topics.json")
    for topic in topics:
        topic_path(topic)
    text = (rows[key].get("title") or "") + " " + rows[key]["first_page"]
    suggestions = [t for t, words in topics.items() if any(w.casefold() in text.casefold() for w in words)]
    request = dict(schema=1, inputs=inputs, files={a: str(p) for a, p in sources.items()},
                   scans={a: f"{inputs[a]}.json" for a, p in sources.items() if p.suffix.lower() == ".pdf"},
                   topics=list(topics), suggestions=suggestions, output="register.json")
    save(work / "request.json", request)
    return work, sources, request


def publish(request, sources, work, job, dest, mode, entries):
    data = read(work / "register.json")
    if data.get("inputs") != request["inputs"]:
        raise ValueError("Bind the review to request.json inputs including supplements")
    data["id"] = request["inputs"]["main"]
    entry = describe(data, data["id"], read(job / "topics.json"))
    uid, name = entry["uid"], entry["name"]
    if uid in entries:
        found = entries[uid]
        folder = check_entry(found)
        if found["source"] != entry["source"] or found["inputs"] != entry["inputs"]:
            raise ValueError(f"Same publication with different PDF or attachments. Review version: {folder}")
        return dict(status="已有成品", done=True, output=str(folder))
    root = dest if mode == "ppt" else within(dest, ROOT)
    parent = within(root, entry["topic"]) if mode != "ppt" else root
    final = within(parent, name)
    if final.exists() or final.is_symlink():
        raise FileExistsError(f"Existing folder protected: {final}")
    parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".p2p-", dir=dest) as tmp:
        stage = Path(tmp)
        audits = prepare_art(data, sources, work, stage)
        result = stage / "result"
        build(stage / "register.json", result, "ppt" if mode == "ppt" else "both",
              track=False, min_ppi=MIN_PPI)
        ppt = result / f"{name}.pptx"
        (result / "paper.pptx").rename(ppt)
        quality = read(result / "quality.json")
        quality.update(masters=audits, min_ppi=MIN_PPI)
        save(result / "quality.json", quality)
        if mode != "ppt":
            archive = result / "knowledge.zip"
            with ZipFile(archive) as z:
                z.extractall(stage / "book")
            book = stage / "book" / data["id"]
            note = result / f"{name}.md"
            body = (book / f"{data['id']}.md").read_text(encoding="utf-8")
            assets = book / "assets"
            if assets.exists():
                assets.rename(result / "assets")
            actual = {f.name: sha(f) for f in (result / "assets").glob("*")}
            if actual != expected_hashes(data, audits):
                raise ValueError("The note and the approved masters differ")
            archive.unlink()
            pdf = result / f"{name}.pdf"
            shutil.copyfile(sources["main"], pdf)
            links = [link(note, pdf, "原文 PDF"), link(note, ppt, "精读 PPT")]
            for alias, source in sources.items():
                if alias == "main":
                    continue
                target = result / "附件" / (alias[:8] + "_" + safe_part(source.name))
                target.parent.mkdir(exist_ok=True)
                shutil.copyfile(source, target)
                links.append(link(note, target, source.name))
            nav = [link(final / note.name, root / p / "专题索引.md", p)
                   for p in [entry["topic"], *entry["related_topics"]]]
            note.write_text(note_header(entry) + " · ".join(nav) + "\n\n" + " · ".join(links)
                            + "\n\n" + body, encoding="utf-8")
        entry["files"] = [f.relative_to(result).as_posix() for f in result.rglob("*") if f.is_file()]
        save(result / RECEIPT, entry)
        result.rename(final)
    entry["folder"] = final
    entries[uid] = entry
    return dict(status="已生成" if mode == "ppt" else "已归档", output=str(final), done=True,
                items=len(data["expected"]), missing=quality["missing"], masters=len(audits),
                warnings=[a["label"] for a in audits if a["source_warning"]])


def expected_hashes(data, audits):
    hashes = iter(a["sha256"] for a in audits)
    names = [(f"item-{n:03}-{j}{Path(file).suffix}", next(hashes))
             for n, item in enumerate(data["items"], 1)
             for j, file in enumerate(item["assets"], 1)]
    return dict(names)


def run(args, rows, config):
    job = args.job
    mode = config["mode"]
    dest = Path(config["destination"])
    if mode == "vault" and not dest.is_dir():
        raise ValueError("Selected vault is unavailable. Reconnect before continuing.")
    dest.mkdir(exist_ok=True)
    keys = args.ids or [k for k, r in rows.items() if r["role"] == "primary"]
    count = 0
    with locked(dest):
        entries = catalog(dest if mode == "ppt" else within(dest, ROOT))
        existing = {r["source"]: r for r in entries.values()}
        for key in keys:
            inputs = group(rows, key)
            work = job / "papers" / key
            previous = existing.get(key)
            if previous and previous["inputs"] == inputs:
                try:
                    output = check_entry(previous)
                    if state(job, key, rows).get("done"):
                        continue
                    outcome = dict(status="已有成品", done=True, output=str(output))
                except ValueError as exc:
                    outcome = dict(status="成品目录缺失", error=str(exc))
                work.mkdir(parents=True, exist_ok=True)
                save(work / "status.json", dict(inputs=inputs, **outcome))
                continue
            if not (work / "register.json").exists() and not args.adapter:
                continue
            if args.limit is not None and count >= args.limit:
                break
            count += 1
            work.mkdir(parents=True, exist_ok=True)
            save(work / "status.json", dict(status="处理中", inputs=inputs))
            try:
                work, sources, request = prepare(job, rows, key)
                if args.adapter and not (work / "register.json").exists():
                    try:
                        subprocess.run([sys.executable, str(args.adapter.resolve(strict=True)),
                                        str(work / "request.json")], cwd=work, check=True)
                    except BaseException:
                        partial = work / "register.json"
                        if partial.is_file():
                            partial.replace(work / "unverified.json")
                        raise
                outcome = publish(request, sources, work, job, dest, mode, entries)
            except (Exception, SystemExit) as exc:
                outcome = dict(status="处理失败", error=str(exc))
            save(work / "status.json", dict(inputs=inputs, **outcome))
        summary = report(job, rows)
        if entries:
            if mode == "ppt":
                record_many([entry["bibliography"] for entry in entries.values()], dest)
            else:
                rebuild(dest, entries)
    return summary


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="command", required=True)
    scan_cli = sub.add_parser("scan")
    scan_cli.add_argument("source", type=Path)
    scan_cli.add_argument("job", type=Path)
    scan_cli.add_argument("--topics", type=Path)
    modes = scan_cli.add_mutually_exclusive_group()
    modes.add_argument("--vault", type=Path)
    modes.add_argument("--portable", action="store_true")
    modes.add_argument("--ppt-only", action="store_true")
    route_cli = sub.add_parser("route")
    route_cli.add_argument("job", type=Path)
    route_cli.add_argument("ids", nargs="+")
    decision = route_cli.add_mutually_exclusive_group(required=True)
    decision.add_argument("--primary", action="store_true")
    decision.add_argument("--attach", metavar="MAIN_ID")
    decision.add_argument("--exclude", metavar="REASON")
    prepare_cli = sub.add_parser("prepare")
    prepare_cli.add_argument("job", type=Path)
    prepare_cli.add_argument("id")
    run_cli = sub.add_parser("run")
    run_cli.add_argument("job", type=Path)
    run_cli.add_argument("ids", nargs="*")
    run_cli.add_argument("--adapter", type=Path)
    run_cli.add_argument("--limit", type=int)
    sub.add_parser("status").add_argument("job", type=Path)
    index_cli = sub.add_parser("index")
    index_cli.add_argument("vault", type=Path)
    index_cli.add_argument("--overviews", type=Path)
    args = cli.parse_args()
    if args.command == "index":
        vault = args.vault.expanduser().resolve(strict=True)
        with locked(vault):
            entries = catalog(within(vault, ROOT))
            if not entries:
                raise ValueError("No managed papers")
            rebuild(vault, entries, read(args.overviews) if args.overviews else None)
        return {"indexed": len(entries)}
    args.job = args.job.expanduser().resolve()
    if args.command == "scan":
        return scan(args)
    with locked(args.job):
        job = args.job
        rows = read(job / "queue.json")
        if args.command == "status":
            return report(job, rows)
        if args.command == "route":
            return route(args, rows)
        group_attachments(rows)
        environment()
        if args.command == "prepare":
            work, _, _ = prepare(job, rows, args.id)
            return {"request": str(work / "request.json")}
        return run(args, rows, read(job / "job.json"))


if __name__ == "__main__":
    try:
        result = main()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        errors = {"处理失败", "读取失败", "材料变化待核对", "成品目录缺失"}
        if result.get("counts", {}).keys() & errors:
            raise SystemExit(1)
    except Exception as error:
        sys.exit(str(error))
