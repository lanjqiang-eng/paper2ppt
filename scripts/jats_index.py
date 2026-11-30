"""Index labelled article objects and exact cross-references in a JATS XML file."""
import json
import sys
from xml.etree import ElementTree as ET


def words(node):
    return " ".join("".join(node.itertext()).split()) if node is not None else ""


def index(path):
    root = ET.parse(path).getroot()
    for node in root.iter():
        node.tag = node.tag.split("}")[-1]
    parents = {child: parent for parent in root.iter() for child in parent}

    def ancestors(node):
        while node in parents:
            node = parents[node]
            yield node

    objects = {}
    for node in root.iter():
        if node.tag in {"fig", "table-wrap", "supplementary-material"}:
            key = node.get("id") or f"unlabelled-{len(objects) + 1}"
            objects[key] = dict(kind=node.tag, label=words(node.find("label")),
                                caption=words(node.find("caption")), mentions=[])
    for p in root.iter("p"):
        chain = list(ancestors(p))
        if any(n.tag in {"caption", "table-wrap", "ref-list", "fig", "table-wrap-foot"} for n in chain):
            continue
        section = next((words(n.find("title")) for n in chain if n.tag == "sec"), "")
        targets = {rid for x in p.iter("xref") for rid in x.get("rid", "").split()}
        for rid in targets.intersection(objects):
            objects[rid]["mentions"].append(dict(section=section, paragraph=words(p)))
    return objects


if __name__ == "__main__":
    print(json.dumps(index(sys.argv[1]), ensure_ascii=False, indent=2))
