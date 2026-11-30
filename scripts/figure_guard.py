"""Extract verified source art, fit it into a PPTX, and check the saved deck."""
import argparse
import hashlib
import json
import math
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.util import Inches


def extract(args):
    import fitz
    with fitz.open(args.pdf) as doc:
        if not 1 <= args.page <= len(doc):
            raise ValueError("Invalid 1-based page")
        page = doc[args.page - 1]
        if args.xref is not None:
            images = {i[0]: i for i in page.get_images(full=True)}
            image = images.get(args.xref)
            if not image or image[1]:
                raise ValueError("Image absent or masked; render the verified bounding box")
            raw = doc.extract_image(args.xref)
            if args.output.suffix.lower().lstrip(".") not in {raw["ext"], "jpg" if raw["ext"] == "jpeg" else raw["ext"]}:
                raise ValueError("Use source extension: " + raw["ext"])
            args.output.write_bytes(raw["image"])
        else:
            box = fitz.Rect(args.clip)
            if box.is_empty or not page.rect.contains(box) or args.dpi <= 0:
                raise ValueError("Invalid page clip or dpi")
            if args.output.suffix.lower() != ".png":
                raise ValueError("Use PNG for page regions")
            page.get_pixmap(clip=box, dpi=args.dpi, alpha=False).save(args.output)


def records(path):
    rows = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(rows, list) or not rows:
        raise ValueError("Expected at least one figure placement")
    seen = set()
    for row in rows:
        key = row["slide"], row["id"]
        if key in seen or row["slide"] < 1 or not row["id"].strip():
            raise ValueError(f"Invalid or duplicate placement: {key}")
        seen.add(key)
        yield row, path.parent / row["asset"]


def process(args):
    deck = Presentation(args.deck)
    placing = args.command == "place"
    if placing and args.output.resolve() == args.deck.resolve():
        raise ValueError("Write to a new PPTX")
    failures = []
    for row, path in records(args.manifest):
        slide = deck.slides[row["slide"] - 1]
        name = "paper2ppt:" + row["id"]
        pics = [s for s in slide.shapes if s.name == name]
        with Image.open(path) as im:
            w, h = im.size
        x, y, bw, bh = row["box"]
        if not all(map(math.isfinite, (x,y,bw,bh))) or min(x,y)<0 or min(bw,bh)<=0:
            raise ValueError("Invalid box in inches")
        scale = min(bw / w, bh / h)
        shape_box = tuple(Inches(v) for v in (x+(bw-w*scale)/2, y+(bh-h*scale)/2, w*scale, h*scale))
        if placing:
            if pics:
                raise ValueError(f"{name} already placed")
            pic = slide.shapes.add_picture(str(path), *shape_box)
            pic.name = name
            continue
        if len(pics) != 1 or pics[0].shape_type != MSO_SHAPE_TYPE.PICTURE:
            failures.append(f"{name}: missing or duplicate ordinary picture")
            continue
        pic = pics[0]
        geometry = (pic.left,pic.top,pic.width,pic.height)
        issues = []
        if max(abs(a-b) for a,b in zip(geometry,shape_box)) > Inches(.005):
            issues.append("position or aspect ratio differs from contain box")
        if pic.rotation or any((pic.crop_left,pic.crop_top,pic.crop_right,pic.crop_bottom)):
            issues.append("rotation or cropping")
        if min(pic.left,pic.top)<0 or pic.left+pic.width>deck.slide_width+2 or pic.top+pic.height>deck.slide_height+2:
            issues.append("outside slide")
        if hashlib.sha256(pic.image.blob).digest()!=hashlib.sha256(path.read_bytes()).digest():
            issues.append("embedded bytes differ from approved source")
        ppi = min(w / (pic.width / Inches(1)), h / (pic.height / Inches(1)))
        if ppi < args.min_ppi:
            issues.append(f"below {args.min_ppi:g} PPI at this placement")
        print(f"slide {row['slide']} {name}: {w}x{h}, {ppi:.1f} PPI")
        if issues:
            failures.append(f"{name}: "+", ".join(issues))
    if failures:
        raise SystemExit("\n".join(failures))
    if placing:
        deck.save(args.output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    ex = sub.add_parser("extract")
    ex.add_argument("pdf",type=Path)
    ex.add_argument("page",type=int)
    ex.add_argument("output",type=Path)
    group=ex.add_mutually_exclusive_group(required=True)
    group.add_argument("--xref",type=int)
    group.add_argument("--clip",type=float,nargs=4)
    ex.add_argument("--dpi",type=int,default=360)
    for name in ("place","check"):
        p=sub.add_parser(name)
        p.add_argument("deck",type=Path)
        p.add_argument("manifest",type=Path)
        if name=="place":
            p.add_argument("output",type=Path)
        else:
            p.add_argument("--min-ppi",type=float,default=150)
    args=parser.parse_args()
    if args.command=="extract":
        extract(args)
    else:
        process(args)
