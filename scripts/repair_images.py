"""Audit a paper2ppt vault. Write only with --apply, retaining originals and a backup."""
import argparse
import json
import os
import re
import shutil
import tempfile
from collections import Counter, defaultdict
from contextlib import nullcontext
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from catalog import RECEIPT, locked, read, within
from image_links import (LEGACY, MAP, image_map, image_record, paper_key,
                         section_links, sha, validate_map)
from masters import orient, pdf_art


def legacy_rows(folder, body):
    # Old portable ZIPs have no independent source checksums. Never look up a
    # basename outside the paper, including when an Obsidian link is ambiguous.
    rows = []
    key = paper_key({"id": folder.name, "citation": body})
    for label, _, match in section_links(body):
        name = (match["md"] or match["wiki"]).removeprefix("./").removeprefix("assets/")
        parsed = LEGACY.fullmatch(name)
        if not parsed:
            continue
        if not label:
            raise ValueError("Missing heading. Verify this note manually.")
        local = within(folder, "assets", name)
        rows.append(image_record(key, label, int(parsed[1]), int(parsed[2]), sha(local), local.suffix))
    if not rows:
        raise ValueError("No recognized legacy attachments. Check the original note.")
    return image_map(key, rows)


def original_rows(info, quality):
    """Match pre-upgrade output by item and part number, never directory order."""
    files = []
    for name in info["files"]:
        if name.startswith("assets/"):
            match = LEGACY.fullmatch(name[7:])
            if match:
                files.append((int(match[1]), int(match[2]), Path(name).suffix))
    masters = quality["masters"]
    if not files and all("path" in master for master in masters):
        files = [(m["number"], m["part"], Path(m["path"]).suffix) for m in masters]
    if len(files) != len(masters):
        raise ValueError("Inventory and source records disagree")
    key = info["source"]
    rows = [image_record(key, m["label"], n, j, m["sha256"], ext)
            for (n, j, ext), m in zip(sorted(files), masters)]
    return image_map(key, rows)


def rewrite(body, mapping):
    """Use the original heading as the anchor even if the current URL is wrong."""
    groups = defaultdict(list)
    for row in mapping["images"]:
        groups[row["label"].strip()].append(row)
    found = defaultdict(list)
    for label, offset, match in section_links(body):
        if label in groups:
            found[label].append((offset, match))
    edits = []
    for label, rows in groups.items():
        if len(found[label]) != len(rows):
            raise ValueError(f"Check heading and number of images manually: {label}")
        for (offset, match), row in zip(found[label], rows):
            target = "./" + row["path"]
            if match["md"] == target or match["wiki"] == row["path"]:
                continue
            if match["md"]:
                start, end = match.span("md")
                replacement = target
            else:
                start, end = match.span("wiki")
                replacement = row["path"]
            edits.append((offset + start, offset + end, replacement))
    for start, end, replacement in sorted(edits, reverse=True):
        body = body[:start] + replacement + body[end:]
    return body, len(edits)


def extract(folder, info, master, temp, hashes):
    import fitz
    spec = master["source"]
    ref = spec.get("pdf", "main")
    key = info["inputs"][ref]
    if ref == "main":
        src = within(folder, folder.name + ".pdf")
    else:
        options = [name for name in info["files"] if name.startswith("附件/" + key[:8] + "_")]
        if len(options) != 1:
            raise ValueError(f"Cannot uniquely identify supplement {key}")
        src = within(folder, options[0])
    if src not in hashes:
        hashes[src] = sha(src)
    if not re.fullmatch("[0-9a-f]{16}", key) or not hashes[src].startswith(key):
        raise ValueError(f"Source PDF fingerprint changed: {src.name}")
    with fitz.open(src) as document:
        photo, _ = pdf_art(document, spec, temp)
    photo = orient(photo, spec, temp)
    if sha(photo) != master["sha256"]:
        raise ValueError(f"PDF extraction disagrees with the recorded master: {master['label']}")
    return photo


def commit(folder, changes, backup):
    """Snapshot changed files before replacing images, metadata, and finally the note."""
    with ZipFile(backup, "x", compression=ZIP_DEFLATED) as archive:
        for path in changes:
            if path.exists():
                archive.write(path, path.relative_to(folder))
    written = []
    try:
        for dest, source in changes.items():
            dest.parent.mkdir(exist_ok=True)
            source.replace(dest)
            written.append(dest)
    except BaseException:
        with ZipFile(backup) as archive:
            for path in reversed(written):
                name = path.relative_to(folder).as_posix()
                if name in archive.namelist():
                    archive.extract(name, folder)
                else:
                    path.unlink(missing_ok=True)
        raise


def process(folder, work, backup, apply, deep, legacy, owners):
    note = within(folder, folder.name + ".md")
    body = note.read_bytes().decode("utf-8")
    receipt = within(folder, RECEIPT)
    map_file = within(folder, MAP)
    quality_file = within(folder, "quality.json")
    info = read(receipt) if receipt.is_file() else None
    quality = read(quality_file) if quality_file.is_file() else {}
    checks = quality.get("masters", [])
    if info and "masters" in quality:
        if info["name"] != folder.name or info["source"] != info["inputs"]["main"]:
            raise ValueError("Check paper identity and folder name")
        mapping = original_rows(info, quality)
        if map_file.exists() and read(map_file) != mapping:
            raise ValueError("Conflicting image map and quality report")
    elif map_file.is_file():
        mapping = read(map_file)
        if info and info["source"] != mapping["paper"]:
            raise ValueError("This image map belongs to another paper")
    elif legacy and not info:
        mapping = legacy_rows(folder, body)
    else:
        raise ValueError("Missing original image audit. Check the PDF and the paper's assets manually.")
    validate_map(folder, mapping)
    images = mapping["images"]
    if len({r["path"] for r in images}) != len(images):
        raise ValueError("Repeated image identifiers")
    updated, count = rewrite(body, mapping)
    changes = {}
    hashes = {}
    recovered = 0
    verified = 0
    for i, row in enumerate(images):
        target = within(folder, row["path"])
        correct = target.is_file() and sha(target) == row["sha256"]
        old = within(folder, "assets", f"item-{row['number']:03}-{row['part']}{target.suffix}")
        candidate = None
        if not correct and old.is_file() and sha(old) == row["sha256"]:
            candidate = old
        master = checks[i] if checks and info else None
        if master and "publisher_file" not in master["source"] and (deep or not (correct or candidate)):
            extracted = extract(folder, info, master, work / f"extracted-{i}", hashes)
            candidate = candidate or extracted
            verified += 1
        if not correct:
            if not candidate:
                raise ValueError(f"Missing or changed master. Review original: {row['label']}")
            staged = work / f"copy-{i}"
            shutil.copyfile(candidate, staged)
            changes[target] = staged
            recovered += int(candidate != old)
        owners[row["sha256"]].add(str(folder))
    if info:
        if checks and any("path" not in master for master in checks):
            for master, row in zip(checks, images, strict=True):
                master.update(row)
            changes[quality_file] = work / "quality.json"
            changes[quality_file].write_text(json.dumps(quality, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        original = info["files"]
        keep = [f for f in original if not (f.startswith("assets/") and LEGACY.fullmatch(f[7:]))]
        files = list(dict.fromkeys(keep + [row["path"] for row in images] + [MAP]))
        if files != original:
            info["files"] = files
            changes[receipt] = work / "record.json"
            changes[receipt].write_text(json.dumps(info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if not map_file.exists():
        changes[map_file] = work / MAP
        changes[map_file].write_text(json.dumps(mapping, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if count:
        changes[note] = work / "note.md"
        changes[note].write_bytes(updated.encode("utf-8"))
    result = dict(images=len(images), links=count, recovered=recovered, verified_from_pdf=verified)
    if not info:
        result["source_status"] = "独立知识包，仅核对本篇文件，需对照原文"
    if changes and apply:
        if note.read_bytes() != body.encode("utf-8"):
            raise ValueError("Note changed during audit. Retry.")
        backup.parent.mkdir(exist_ok=True)
        commit(folder, changes, backup)
        result["backup"] = str(backup)
    result["status"] = ("已更新" if apply else "可修复") if changes else "通过"
    return result


def audit(vault, apply=False, deep=False, legacy=False):
    vault = vault.expanduser().resolve(strict=True)
    if not vault.is_dir():
        raise ValueError("Select the vault or paper directory")
    reports = []
    owners = defaultdict(set)
    with locked(vault) if apply else nullcontext():
        for base, dirs, files in os.walk(vault):
            folder = Path(base)
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not (folder / d).is_symlink())
            if folder.name + ".md" not in files:
                if MAP in files or (RECEIPT in files and any(p.endswith(".md") for p in files)):
                    reports.append(dict(folder=str(folder), status="待核对", error="Note has been renamed"))
                continue
            if MAP not in files and RECEIPT not in files and "assets" not in dirs:
                continue
            try:
                with tempfile.TemporaryDirectory(prefix=".p2p-images-", dir=folder if apply else None) as tmp:
                    backup = within(vault, ".paper2ppt-backups", Path(tmp).name.lstrip(".") + ".zip")
                    result = process(folder, Path(tmp), backup, apply, deep, legacy, owners)
            except Exception as exc:
                result = dict(status="待核对", error=str(exc))
            reports.append(dict(folder=str(folder), **result))
    return dict(counts=dict(Counter(r["status"] for r in reports)), papers=reports,
                shared_images={key: sorted(names) for key, names in owners.items() if len(names) > 1})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("vault", type=Path)
    cli.add_argument("--apply", action="store_true", help="Back up and update confirmed references")
    cli.add_argument("--verify-pdf", action="store_true", help="Re-extract all verifiable PDF masters")
    cli.add_argument("--legacy", action="store_true", help="Include manually verified pre-manifest ZIP notes")
    args = cli.parse_args()
    report = audit(args.vault, args.apply, args.verify_pdf, args.legacy)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report["counts"].get("待核对") or report["shared_images"]:
        raise SystemExit(1)
