"""Build the standard paper2ppt outputs from one reviewed evidence register."""
import argparse
import json
import sqlite3
import sys
import tempfile
import math
import re
import unicodedata
from contextlib import redirect_stdout
from importlib import metadata
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def environment():
    versions = {}
    problems = []
    for line in (ROOT / "requirements.txt").read_text().splitlines():
        name, wanted = line.split("==")
        try:
            actual = metadata.version(name)
        except metadata.PackageNotFoundError:
            actual = "missing"
        versions[name] = actual
        if actual != wanted:
            problems.append(f"{name}: expected {wanted}, found {actual}")
    if problems:
        raise ValueError("\n".join(problems) + "\nInstall requirements.txt in a dedicated environment")
    return versions


def read_register(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    for key in ("id", "title", "summary", "citation", "coverage"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise ValueError(f"Missing {key}")
    labels = [i["label"] for i in data["items"]]
    expected = data["expected"]
    if not labels or len(set(labels)) != len(labels) or len(expected) != len(set(expected)) or set(labels) != set(expected):
        raise ValueError(f"Inventory mismatch: expected {expected}, registered {labels}")
    for item in data["items"]:
        for key in ("label","guide","findings","source"):
            if not isinstance(item.get(key), str) or not item[key].strip():
                raise ValueError(f"Missing {key} for {item['label']}")
        if not (item.get("assets") or item.get("missing") or item.get("kind") == "text" or item.get("table")):
            raise ValueError(f"No source art or explicit missing reason for {item['label']}")
        for name in item.get("assets", []):
            asset = (path.parent / name).resolve()
            if not asset.is_relative_to(path.parent.resolve()) or not asset.is_file():
                raise ValueError(f"Missing or external asset: {name}")
    return data


def inspect_pdf(path, output):
    import fitz
    pages = []
    with fitz.open(path) as doc:
        for n, page in enumerate(doc, 1):
            text = page.get_text(sort=True)
            mentions = re.findall(r"\b(?:Extended Data Fig(?:ure)?|Fig(?:ure)?|Table)\.?\s+S?\d+[A-Za-z]?", text, re.I)
            images = [dict(xref=im["xref"], width=im["width"], height=im["height"], box=list(im["bbox"]))
                      for im in page.get_image_info(xrefs=True)]
            vectors = page.get_cdrawings()
            pages.append(dict(page=n, text=text, candidate_mentions=mentions, images=images,
                              vector_paths=len(vectors), bounds=list(page.rect)))
    with output.open("x", encoding="utf-8") as handle:
        json.dump(dict(source=path.name, pages=pages), handle, ensure_ascii=False, indent=2)


def build(register, target, mode, vault=None, *, track=True, min_ppi=150):
    from PIL import Image
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor
    from pptx.oxml.xmlchemy import OxmlElement
    from figure_guard import process
    from export_notes import export

    versions = environment()
    data = read_register(register)
    if target.exists():
        raise ValueError("Use a new output directory")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        work = Path(tmp)
        result = work / "result"
        result.mkdir()
        deck = Presentation()
        deck.slide_width, deck.slide_height = Inches(13.333), Inches(7.5)
        placements, ranges = [], []

        def box(slide, x, y, w, h, text, size, color="17364B"):
            frame = slide.shapes.add_textbox(*map(Inches,(x,y,w,h))).text_frame
            frame.word_wrap = True
            frame.text = text
            frame.margin_left = frame.margin_right = 0
            frame.margin_top = frame.margin_bottom = 0
            for p in frame.paragraphs:
                p.space_after = Pt(2)
                p.line_spacing = 1.08
                for run in p.runs:
                    run.font.name, run.font.size = "Microsoft YaHei", Pt(size)
                    run.font.color.rgb = RGBColor.from_string(color)
                    if size >= 24 or p.text in ("怎么看", "正文证据"):
                        run.font.bold = True
                        run.font.color.rgb = RGBColor.from_string("115C66")
                    ea = OxmlElement("a:ea")
                    ea.set("typeface","Microsoft YaHei")
                    run._r.get_or_add_rPr().append(ea)

        def page(title, notes):
            slide = deck.slides.add_slide(deck.slide_layouts[6])
            box(slide,.4,.2,12.45,.94,title,24)
            box(slide,.4,7.02,12.4,.38,f"{len(deck.slides):02d}    {data['citation'][:115]}",10)
            slide.notes_slide.notes_text_frame.text = notes
            return slide

        def chunks(value, width, lines):
            # Let the presentation engine wrap runs. Split slides at sentence boundaries.
            def length(t):
                return sum(1 if unicodedata.east_asian_width(c) in "WFA" else .62 for c in t)

            def cost(t):
                return sum(max(1, math.ceil(length(p) / width)) for p in t.split("\n"))

            pages = []
            block = ""
            for para in value.splitlines():
                if not para.strip():
                    continue
                parts = re.split(r"(?<=[。！？；])", para)
                for i, part in enumerate(parts):
                    if not part:
                        continue
                    sep = "\n" if block and i == 0 else ""
                    if block and cost(block + sep + part) > lines:
                        pages.append(block)
                        block, sep = "", ""
                    while cost(part) > lines:
                        stop = width * lines
                        pages.append(part[:stop])
                        part = part[stop:]
                    block += sep + part
            if block:
                pages.append(block)
            return pages

        for part in chunks(data["summary"],44,8):
            box(page(data["title"],data["citation"]+"\n"+data["summary"]),.6,1.45,12,5,part,18)
        for i,item in enumerate(data["items"]):
            start = len(deck.slides)+1
            notes = "\n".join([item["label"], item["guide"], item["findings"], item["source"]])
            body = "怎么看\n"+item["guide"]+"\n\n正文证据\n"+item["findings"]
            if item.get("missing"):
                body += "\n材料缺失："+item["missing"]
            assets = item.get("assets", [])
            parts = chunks(body, 18 if assets else 46, 13)
            for j in range(max(len(parts), 1 if item.get("enlarge") else len(assets))):
                caption = item["label"] + ("（续）" if j else "")
                slide = page(caption, notes)
                if assets:
                    asset = (register.parent/assets[min(j,len(assets)-1)]).resolve()
                    with Image.open(asset) as im:
                        width, height = im.size
                    # Allow modest placement adjustment, never enlarge the source pixels.
                    size = max(.8, min(1, max(width/7.5, height/5.55)/min_ppi)) if min_ppi > 150 else 1
                    frame = [4.2 - 3.75*size, 4.075 - 2.775*size, 7.5*size, 5.55*size]
                    placements.append(dict(slide=len(deck.slides),id=f"item-{i+1}",asset=str(asset),box=frame))
                box(slide,8.12 if assets else .6,1.30,4.75 if assets else 12,5.58,parts[j] if j<len(parts) else item["label"],16)
            if item.get("enlarge"):
                for index, filename in enumerate(assets, 1):
                    asset = (register.parent / filename).resolve()
                    with Image.open(asset) as im:
                        max_width = min(12.4, im.width / min_ppi)
                        max_height = min(6.05, im.height / min_ppi)
                    label = f"图版 {index}/{len(assets)}" if len(assets) > 1 else "全图"
                    if item.get("art"):
                        label = item["art"][index-1].get("detail") or label
                    page(item["label"] + " · " + label, notes)
                    frame = [(13.333-max_width)/2, .88+(6.05-max_height)/2, max_width, max_height]
                    placements.append(dict(slide=len(deck.slides), id=f"full-{i+1}", asset=str(asset), box=frame))
            rows = item.get("table", [])
            if rows:
                if not rows[0] or any(len(row)!=len(rows[0]) for row in rows):
                    raise ValueError("Table needs rectangular rows and a header")
                for k in range(1,max(2,len(rows)),8):
                    section = [rows[0]]+rows[k:k+8]
                    s = page(item["label"] + " · 表格数据",notes)
                    table = s.shapes.add_table(len(section),len(rows[0]),Inches(.55),Inches(1.4),Inches(12.2),Inches(5)).table
                    for row,values in enumerate(section):
                        for col,value in enumerate(values):
                            cell = table.cell(row, col)
                            cell.text = str(value)
                            cell.fill.solid()
                            cell.fill.fore_color.rgb = RGBColor.from_string("115C66" if row == 0 else "EFF5F6")
                            for paragraph in cell.text_frame.paragraphs:
                                paragraph.font.size = Pt(13)
                                paragraph.font.color.rgb = RGBColor.from_string("FFFFFF" if row == 0 else "17364B")
            ranges.append(f"{item['label']}　P{start}–{len(deck.slides)}")
        inventory = "\n".join(ranges)+"\n"+data["coverage"]
        for part in chunks(inventory,48,11):
            box(page("图表覆盖与缺失材料",inventory),.55,1.4,12.2,5.5,part,17)
        report = dict(tool_versions=versions,expected=data["expected"],pages=ranges,mode=mode,
                      missing={i["label"]:i["missing"] for i in data["items"] if i.get("missing")})
        if mode != "notes":
            final = result/"paper.pptx"
            if placements:
                manifest = work/"placements.json"
                manifest.write_text(json.dumps(placements),encoding="utf-8")
                draft = work/"draft.pptx"
                deck.save(draft)
                process(SimpleNamespace(command="place",deck=draft,output=final,manifest=manifest))
                log = StringIO()
                with redirect_stdout(log):
                    process(SimpleNamespace(command="check",deck=final,manifest=manifest,min_ppi=min_ppi))
                report["image_checks"] = log.getvalue().splitlines()
            else:
                deck.save(final)
            reopened = Presentation(final)
            if not all(s.notes_slide.notes_text_frame.text for s in reopened.slides):
                raise ValueError("Missing speaker notes")
        if mode != "ppt":
            archive = result/"knowledge.zip"
            export(register,archive,include_pdf=mode=="ima")
            with ZipFile(archive) as z:
                if z.testzip():
                    raise ValueError("Invalid knowledge archive")
        (result/"quality.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
        result.rename(target)
    if not track:
        return
    from reading_list import directory, record
    try:
        record({"title": data["title"], **data.get("bibliography", {})}, directory(vault))
    except (OSError, ValueError, sqlite3.Error) as error:
        print(f"Outputs saved. Reading list update failed: {error}", file=sys.stderr)


if __name__ == "__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    subs=cli.add_subparsers(dest="command",required=True)
    subs.add_parser("doctor")
    scan=subs.add_parser("inspect")
    scan.add_argument("pdf",type=Path)
    scan.add_argument("out",type=Path)
    cmd=subs.add_parser("build")
    cmd.add_argument("register",type=Path)
    cmd.add_argument("out",type=Path)
    cmd.add_argument("--mode",choices=["ppt","notes","both","ima"],default="ppt")
    args=cli.parse_args()
    try:
        if args.command=="doctor":
            print(json.dumps(environment(),indent=2))
        elif args.command=="inspect":
            environment()
            inspect_pdf(args.pdf,args.out)
        else:
            build(args.register,args.out,args.mode)
    except (ValueError,KeyError,OSError,ImportError) as error:
        sys.exit(str(error))
