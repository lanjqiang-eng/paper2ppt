"""Name and verify note images independently of the vault's attachment lookup."""
import hashlib
import json
import re

MAP = "image-map.json"
LEGACY = re.compile(r"item-(\d+)-(\d+)\.(png|jpe?g)$", re.I)
IMAGE = re.compile(r"!\[[^\]\n]*\]\((?P<md>[^)\n]+)\)|!\[\[(?P<wiki>[^|\]\n]+)(?:\|[^\]\n]*)?\]\]")


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def paper_key(data):
    source = data.get("inputs", {}).get("main")
    if source and re.fullmatch(r"[a-f0-9]{16}", source):
        return source
    identity = "\n".join(data.get(k, "") for k in ("id", "citation", "title"))
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]


def filename(key, label, number, part, digest, suffix):
    if not isinstance(number, int) or not isinstance(part, int) or min(number, part) < 1:
        raise ValueError("Invalid image number or part")
    if not re.fullmatch(r"[a-f0-9]{16}", key) or not re.fullmatch(r"[a-f0-9]{64}", digest):
        raise ValueError("Invalid paper or image fingerprint")
    if suffix.lower() not in {".png", ".jpg", ".jpeg"}:
        raise ValueError("Expected PNG or JPEG")
    match = re.match(r"(扩展数据|附|主|extended data|supplementary)?\s*"
                     r"(图|表|fig(?:ure)?|table)\.?\s*(s?\d+|[ivx]+)", label, re.I)
    tag = "art"
    if match:
        prefix, kind, index = match.groups()
        group = {"扩展数据": "ED", "extended data": "ED", "附": "S",
                 "supplementary": "S"}.get((prefix or "").lower(), "")
        tag = "Tab" if kind.lower() in ("表", "table") else "Fig"
        index = index.upper()
        tag = group + tag + (index.removeprefix("S") if group == "S" else index)
    return f"p2p-{key}-{tag}-{number:03}-{part}-{digest[:12]}{suffix.lower()}"


def image_record(key, label, number, part, digest, suffix):
    name = filename(key, label, number, part, digest, suffix)
    return dict(label=label, number=number, part=part, sha256=digest, path="assets/" + name)


def image_map(key, images):
    return {"version": 1, "paper": key, "images": images}


def section_links(body):
    """Ignore code examples and only consider embedded images under named headings."""
    section = None
    in_code = False
    offset = 0
    for line in body.splitlines(keepends=True):
        if line.lstrip().startswith(("\x60\x60\x60", "~~~")):
            in_code = not in_code
        elif not in_code:
            heading = re.match(r"^##\s+(.+?)\s*$", line)
            if heading:
                section = heading[1]
            for match in IMAGE.finditer(line):
                yield section, offset, match
        offset += len(line)


def validate_map(root, mapping):
    if mapping["version"] != 1:
        raise ValueError("Unknown image map version")
    for row in mapping["images"]:
        target = root / row["path"]
        name = filename(mapping["paper"], row["label"], row["number"], row["part"],
                        row["sha256"], target.suffix)
        if row["path"] != "assets/" + name or not target.resolve().is_relative_to(root.resolve()):
            raise ValueError(f"Wrong paper or image name: {target}")


def verify(root, body, mapping):
    """Check the actual Markdown targets, owning section, name and full content hash."""
    validate_map(root, mapping)
    links = [(section, match["md"]) for section, _, match in section_links(body)]
    expected = [(row["label"].strip(), "./" + row["path"]) for row in mapping["images"]]
    if links != expected:
        raise ValueError("Markdown image order, heading or target does not match the register")
    for row in mapping["images"]:
        target = root / row["path"]
        if sha(target) != row["sha256"]:
            raise ValueError(f"Changed image bytes: {target}")


def write_map(root, mapping):
    (root / MAP).write_text(json.dumps(mapping, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
