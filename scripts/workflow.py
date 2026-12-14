"""Inventory attached PDFs, build independent papers, and file generated notes."""
import argparse
import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path, PureWindowsPath
from zipfile import ZipFile, BadZipFile

from paper2ppt import build
from image_links import LEGACY, MAP, verify, write_map


def safe_part(part):
    if (not part or part in {".", ".."} or part.startswith(".") or
            part.endswith((" ", ".")) or PureWindowsPath(part).is_reserved() or
            re.search(r'[<>:"/\\|?*\x00-\x1f]', part)):
        raise ValueError(f"Unsupported path component: {part!r}")
    return part


def inventory(files):
    import fitz
    rows = []
    originals = {}
    for path in files:
        row = {"file": str(path)}
        try:
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            row["sha256"] = digest
            if digest in originals:
                row["duplicate_of"] = str(originals[digest])
                rows.append(row)
                continue
            originals[digest] = path
            if path.suffix.lower() == ".pdf":
                with fitz.open(path) as pdf:
                    first_page = pdf[0].get_text()
                    dois = re.findall(r"10\.\d{4,9}/[-._;()/:A-Z0-9]+", first_page, re.I)
                    row.update(pages=len(pdf), title=pdf.metadata.get("title"),
                               doi_candidates=list(dict.fromkeys(d.rstrip(".,") for d in dois)),
                               first_page=first_page[:2500])
            else:
                row["attachment"] = True
        except Exception as error:
            row["error"] = str(error)
        rows.append(row)
    return rows


def file_notes(archive, vault, folder, tags):
    vault = vault.expanduser().resolve(strict=True)
    if not vault.is_dir():
        raise ValueError("Select an existing writable vault directory")
    relative = [safe_part(p) for p in folder.replace("\\", "/").split("/")]
    parent = vault.joinpath(*relative).resolve()
    if not parent.is_relative_to(vault):
        raise ValueError("Destination outside vault")
    parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(archive) as z, tempfile.TemporaryDirectory(dir=parent) as tmp:
        names = [m for m in z.infolist() if not m.is_dir()]
        roots = set()
        seen = set()
        for entry in names:
            parts = [safe_part(p) for p in entry.filename.split("/")]
            if len(parts) < 2 or entry.filename.casefold() in seen:
                raise ValueError("Expected one portable paper directory")
            seen.add(entry.filename.casefold())
            roots.add(parts[0])
            path = Path(tmp).joinpath(*parts)
            path.parent.mkdir(parents=True, exist_ok=True)
            with z.open(entry) as source, path.open("xb") as target:
                shutil.copyfileobj(source, target)
        if len(roots) != 1:
            raise ValueError("Expected exactly one paper per archive")
        slug = roots.pop()
        project = Path(tmp) / slug
        note = project / (slug + ".md")
        body = note.read_text(encoding="utf-8")
        if body.startswith("---"):
            raise ValueError("Existing YAML metadata requires review before import")
        if (project / MAP).is_file():
            verify(project, body, json.loads((project / MAP).read_text(encoding="utf-8")))
        elif any(LEGACY.fullmatch(p.name) for p in (project / "assets").glob("*")):
            from repair_images import legacy_rows, rewrite
            mapping = legacy_rows(project, body)
            body, _ = rewrite(body, mapping)
            for row in mapping["images"]:
                target = project / row["path"]
                old = f"item-{row['number']:03}-{row['part']}{target.suffix}"
                shutil.copyfile(project / "assets" / old, target)
            write_map(project, mapping)
        labels = list(dict.fromkeys(["paper2ppt", "论文精读", "状态/已归档", *tags]))
        if any(not re.fullmatch(r'[\w/-]+', t) for t in labels):
            raise ValueError("Use topic tags without spaces or #")
        front = ["---", "paper_id: " + json.dumps(slug), "status: 已归档", "tags:"]
        front.extend("  - " + json.dumps(t, ensure_ascii=False) for t in labels)
        note.write_text("\n".join([*front, "---", "", body]), encoding="utf-8")
        destination = parent / slug
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(f"Paper folder exists; preserved: {destination}")
        project.rename(destination)
    return destination


def batch(registers, target, mode, vault, folder, tags):
    target.mkdir(parents=True, exist_ok=False)
    rows = []
    used = set()
    for register in registers:
        row = {"register": str(register), "status": "待构建"}
        rows.append(row)
        try:
            data = json.loads(register.read_text(encoding="utf-8"))
            slug = safe_part(data["id"])
            if slug.casefold() in used:
                raise ValueError(f"Duplicate paper id: {slug}")
            used.add(slug.casefold())
            row.update(id=slug, title=data["title"])
            dest = target / slug
            build(register, dest, mode, vault=vault)
            row.update(status="已生成", output=str(dest.resolve()))
            if vault and mode != "ppt":
                row["status"] = "待归档"
                filed = file_notes(dest / "knowledge.zip", vault,
                                   data.get("vault_folder", folder), tags + data.get("tags", []))
                row.update(status="已归档", note=str(filed / (slug + ".md")))
        except (Exception, SystemExit) as error:
            if row["status"] != "待归档":
                row["status"] = "生成失败"
            row["error"] = str(error)
        report = target / "tasks.json"
        draft = report.with_suffix(".tmp")
        draft.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
        draft.replace(report)
    return rows


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    subs = cli.add_subparsers(dest="command", required=True)
    scan = subs.add_parser("inventory")
    scan.add_argument("files", nargs="+", type=Path)
    many = subs.add_parser("batch")
    many.add_argument("target", type=Path)
    many.add_argument("registers", nargs="+", type=Path)
    many.add_argument("--mode", choices=["ppt", "notes", "both", "ima"], default="both")
    one = subs.add_parser("file")
    one.add_argument("archive", type=Path)
    for p in [one, many]:
        p.add_argument("--vault", type=Path)
        p.add_argument("--folder", default="论文精读")
        p.add_argument("--tag", action="append", default=[])
    args = cli.parse_args()
    if args.command == "inventory":
        result = inventory(args.files)
    elif args.command == "file":
        vault = args.vault or os.getenv("PAPER2PPT_VAULT")
        if not vault:
            cli.error("Supply --vault or set PAPER2PPT_VAULT")
        result = str(file_notes(args.archive, Path(vault), args.folder, args.tag))
    else:
        result = batch(args.registers, args.target, args.mode, args.vault, args.folder, args.tag)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if isinstance(result, list) and any("error" in item for item in result):
        raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, BadZipFile) as error:
        raise SystemExit(str(error))
