"""Build the standard paper2ppt outputs from one reviewed evidence register."""
import argparse
import json
import sqlite3
import sys
import tempfile
import textwrap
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
    import re
    import fitz
    pages = []
    with fitz.open(path) as doc:
        for n, page in enumerate(doc, 1):
            text = page.get_text(sort=True)
            mentions = re.findall(r"\b(?:Extended Data Fig(?:ure)?|Fig(?:ure)?|Table)\.?\s+S?\d+[A-Za-z]?", text, re.I)
            images = [dict(xref=im["xref"], width=im["width"], height=im["height"], box=list(im["bbox"]))
                      for im in page.get_image_info(xrefs=True)]
            pages.append(dict(page=n, text=text, candidate_mentions=mentions, images=images))
    with output.open("x", encoding="utf-8") as handle:
        json.dump(dict(source=path.name, pages=pages), handle, ensure_ascii=False, indent=2)


def build(register, target, mode, vault=None):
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
            for p in frame.paragraphs:
                for run in p.runs:
                    run.font.name, run.font.size = "Microsoft YaHei", Pt(size)
                    run.font.color.rgb = RGBColor.from_string(color)
                    ea = OxmlElement("a:ea")
                    ea.set("typeface","Microsoft YaHei")
                    run._r.get_or_add_rPr().append(ea)

        def page(title, notes):
            slide = deck.slides.add_slide(deck.slide_layouts[6])
            box(slide,.4,.2,12.45,.94,title,24)
            box(slide,.4,7.02,12.4,.38,f"{len(deck.slides):02d}    {data['citation'][:115]}",10)
            slide.notes_slide.notes_text_frame.text = notes
            return slide

        def chunks(value,width,lines):
            wrapped = []
            for para in value.splitlines():
                wrapped.extend(textwrap.wrap(para,width) or [""])
            return ["\n".join(wrapped[i:i+lines]) for i in range(0,len(wrapped),lines)]

        for part in chunks(data["summary"],44,8):
            box(page(data["title"],data["citation"]+"\n"+data["summary"]),.6,1.45,12,5,part,18)
        for i,item in enumerate(data["items"]):
            start = len(deck.slides)+1
            notes = "\n".join([item["label"], item["guide"], item["findings"], item["source"]])
            body = "怎么看\n"+item["guide"]+"\n\n正文证据\n"+item["findings"]
            if item.get("missing"):
                body += "\n材料缺失："+item["missing"]
            parts = chunks(body,19,13)
            assets = item.get("assets", [])
            for j in range(max(len(parts),len(assets))):
                slide = page(item["label"],notes)
                if assets:
                    asset = (register.parent/assets[min(j,len(assets)-1)]).resolve()
                    placements.append(dict(slide=len(deck.slides),id=f"item-{i+1}",asset=str(asset),box=[.45,1.3,7.5,5.55]))
                box(slide,8.12 if assets else .6,1.30,4.75 if assets else 12,5.58,parts[j] if j<len(parts) else item["label"],16)
            rows = item.get("table", [])
            if rows:
                if not rows[0] or any(len(row)!=len(rows[0]) for row in rows):
                    raise ValueError("Table needs rectangular rows and a header")
                for k in range(1,max(2,len(rows)),8):
                    section = [rows[0]]+rows[k:k+8]
                    s = page(item["label"],notes)
                    table = s.shapes.add_table(len(section),len(rows[0]),Inches(.55),Inches(1.4),Inches(12.2),Inches(5)).table
                    for row,values in enumerate(section):
                        for col,value in enumerate(values):
                            table.cell(row,col).text=str(value)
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
                    process(SimpleNamespace(command="check",deck=final,manifest=manifest,min_ppi=150))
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
