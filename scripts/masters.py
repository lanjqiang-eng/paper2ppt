"""Produce uncropped masters from reviewed PDF regions or supplied publisher art."""
from contextlib import ExitStack

import fitz
from PIL import Image

from catalog import save, within
from image_links import filename, paper_key, sha

MIN_PPI = 200


def pdf_art(doc, spec, path):
    number = spec["page"]
    if not isinstance(number, int) or not 1 <= number <= len(doc):
        raise ValueError(f"Invalid page: {number}")
    page = doc[number - 1]
    if ("xref" in spec) == ("clip" in spec):
        raise ValueError("Specify exactly one of xref or clip")
    if "xref" in spec:
        xref = spec["xref"]
        refs = {r[0]: r[1] for r in page.get_images(full=True)}
        drawn = {m["xref"] for m in page.get_image_info(xrefs=True)}
        if xref not in drawn or refs.get(xref, 1):
            raise ValueError("Absent or masked object. Use a verified clip.")
        raw = doc.extract_image(xref)
        if raw["ext"] not in {"png", "jpeg", "jpg"}:
            raise ValueError("Use a verified PNG clip for this image encoding")
        target = path.with_suffix("." + raw["ext"])
        target.write_bytes(raw["image"])
        return target, []
    rect = fitz.Rect(spec["clip"])
    dpi = spec.get("dpi", 360)
    if not 300 <= dpi <= 600 or rect.is_empty or not page.rect.contains(rect):
        raise ValueError("Use a valid whole figure region at 300–600 DPI")
    target = path.with_suffix(".png")
    page.get_pixmap(clip=rect, dpi=dpi, alpha=False).save(target)
    layers = []
    for raster in page.get_image_info():
        box = fitz.Rect(raster["bbox"]) * page.rotation_matrix
        if box.is_empty or (box & rect).is_empty:
            continue
        ratio = min(raster["width"] / box.width, raster["height"] / box.height)
        layers.append({"px": [raster["width"], raster["height"]], "source_ppi": round(72 * ratio)})
    return target, layers


def orient(target, spec, base):
    if not spec.get("clockwise"):
        return target
    turn = {90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180,
            270: Image.Transpose.ROTATE_90}[spec["clockwise"]]
    with Image.open(target) as im:
        turned = im.transpose(turn)
    output = base.with_suffix(".png")
    turned.save(output)
    return output


def prepare_art(data, sources, review_dir, stage):
    """sources maps task IDs to original, hash-checked files."""
    audit = []
    key = paper_key(data)
    with ExitStack() as stack:
        docs = {}
        for n, item in enumerate(data["items"], 1):
            specs = item.get("art", [])
            if item.get("assets"):
                raise ValueError("Specify art with source provenance instead of raw assets")
            if not specs and not (item.get("table") or item.get("missing") or item.get("kind") == "text"):
                raise ValueError("Missing full illustration: " + item["label"])
            if item.get("kind") == "text" and not specs and not (item.get("table") or item.get("missing")):
                if not item.get("text_reason"):
                    raise ValueError("Explain text-only content in text_reason")
            paths = []
            for j, spec in enumerate(specs, 1):
                if spec.get("verified") is not True or (j == 1 and spec.get("detail")):
                    raise ValueError("Verify the first full image and every subsequent asset against the source")
                base = stage / f"{key}-{n:03}-{j}"
                if "publisher_file" in spec:
                    original = within(review_dir, spec["publisher_file"])
                    if original.suffix.lower() not in {".png", ".jpeg", ".jpg"} or not spec.get("origin"):
                        raise ValueError("Supply original publisher art with origin")
                    target = base.with_suffix(original.suffix.lower())
                    target.write_bytes(original.read_bytes())
                    layers = []
                else:
                    ref = spec.get("pdf", "main")
                    if ref not in docs:
                        docs[ref] = stack.enter_context(fitz.open(sources[ref]))
                    target, layers = pdf_art(docs[ref], spec, base)
                target = orient(target, spec, base)
                with Image.open(target) as im:
                    im.load()
                    width, height = im.size
                    if im.convert("L").getextrema() in ((255, 255), (0, 0)):
                        raise ValueError("Blank master: " + item["label"])
                if max(width / 7.5, height / 5.55) < MIN_PPI * 0.8:
                    raise ValueError("Insufficient pixels at readable size: " + item["label"])
                digest = sha(target)
                name = filename(key, item["label"], n, j, digest, target.suffix)
                target.rename(stage / name)
                paths.append(name)
                audit.append(dict(label=item["label"], source=spec, width=width, height=height,
                                  sha256=digest, layers=layers, number=n, part=j, path="assets/" + name,
                                  source_warning=any(r["source_ppi"] < MIN_PPI for r in layers)))
            item["assets"] = paths
    save(stage / "register.json", data)
    return audit
