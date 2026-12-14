"""Build a portable per-paper ZIP from a reviewed evidence register."""
import argparse
import json
import re
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
from xml.sax.saxutils import escape

from image_links import image_map, image_record, paper_key, sha, verify, write_map


def export(register, output, include_pdf=False):
    src = register.resolve().parent
    data = json.loads(register.read_text(encoding="utf-8"))
    slug = data["id"]
    if not re.fullmatch(r"[A-Za-z0-9_-]+", slug):
        raise ValueError("Use a filename-safe article id")
    if output.exists():
        raise FileExistsError(output)
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp) / slug
        (root / "assets").mkdir(parents=True)
        blocks = []
        key = paper_key(data)
        images = []

        def add(kind, value):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"Empty {kind} in evidence register")
            blocks.append((kind, value))

        add("title", data["title"])
        add("text", data["citation"])
        add("heading", "研究问题与主要结论")
        add("text", data["summary"])
        for n, item in enumerate(data["items"], 1):
            add("heading", item["label"])
            for j, filename in enumerate(item.get("assets", []), 1):
                asset = (src / filename).resolve()
                if not asset.is_relative_to(src) or asset.suffix.lower() not in {".png", ".jpg", ".jpeg"}:
                    raise ValueError(f"Expected a local PNG or JPEG: {filename}")
                row = image_record(key, item["label"], n, j, sha(asset), asset.suffix)
                images.append(row)
                dest = root / row["path"]
                dest.write_bytes(asset.read_bytes())
                add("image", "./" + row["path"])
            if item.get("table"):
                rows = item["table"]
                table = ["| " + " | ".join(str(c).replace("|", "&#124;").replace("\n", " ") for c in row)
                         + " |" for row in rows]
                table.insert(1, "|" + " --- |" * len(rows[0]))
                add("text", "\n".join(table))
            if item.get("missing"):
                add("text", "缺失材料　" + item["missing"])
            for label, field in [("读图说明", "guide"), ("正文证据", "findings"), ("原文位置", "source")]:
                add("text", label + "　" + item[field].strip() if item[field].strip() else "")
        add("heading", "覆盖清单与缺失材料")
        add("text", data["coverage"])
        md = []
        for kind, value in blocks:
            if kind == "image":
                md.append(f"![{Path(value).stem}]({value})")
            else:
                md.append({"title": "# ", "heading": "## ", "text": ""}[kind] + value)
        note = root / f"{slug}.md"
        note.write_text("\n\n".join(md) + "\n", encoding="utf-8")
        mapping = image_map(key, images)
        verify(root, note.read_text(encoding="utf-8"), mapping)
        write_map(root, mapping)
        if include_pdf:
            render_pdf(root / f"{slug}.pdf", blocks, root)
        with ZipFile(output, "x", compression=ZIP_DEFLATED) as archive:
            for path in sorted(root.rglob("*")):
                if path.is_file():
                    archive.write(path, path.relative_to(root.parent))


def render_pdf(path, blocks, root):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.platypus import Image, Paragraph, SimpleDocTemplate
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=40, rightMargin=40)
    story = []
    for kind, value in blocks:
        if kind == "image":
            image = Image(str(root / value))
            image._restrictSize(doc.width - 14, 365)
            story.append(image)
            continue
        size = {"title": 21, "heading": 15, "text": 11}[kind]
        style = ParagraphStyle(kind, fontName="STSong-Light", fontSize=size,
                               leading=size * 1.5, wordWrap="CJK", spaceAfter=9,
                               keepWithNext=kind in {"heading", "title"})
        story.append(Paragraph(escape(value).replace("\n", "<br/>"), style))
    doc.build(story)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("register", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--ima", action="store_true", help="Include a searchable illustrated PDF (requires reportlab)")
    args = parser.parse_args()
    export(args.register, args.output, args.ima)
