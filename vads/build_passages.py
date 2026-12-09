import json
import re
from pathlib import Path

from vads.config import DOCS_URL, PASSAGES, RAW, VERSIONS, vtuple

MAX_WORDS = 300  

HEADING_CHARS = set("=-~^*\"+#'`")
OBJECT_RE = re.compile(
    r"^(\s*)\.\. (?:py:)?(function|class|method|classmethod|staticmethod|"
    r"data|attribute|exception|decorator|awaitablefunction|awaitablemethod|"
    r"coroutinefunction|coroutinemethod)::\s*(.+)$")
KIND_ALIASES = {"awaitablefunction": "function", "coroutinefunction": "function",
                "awaitablemethod": "method", "coroutinemethod": "method"}
COMMENT_RE = re.compile(r"^(\s*)\.\.(?:\s+(?![\w-]+::)(?!_)|\s*$)")
MODULE_RE = re.compile(r"^\.\. (?:py:)?(?:module|currentmodule)::\s*(\S+)")
VERSION_RE = re.compile(
    r"^(\s*)\.\. (versionadded|versionchanged|deprecated|deprecated-removed|"
    r"versionremoved)::\s*(\d+\.\d+)(?:\.\d+)?(?:\s+(\d+\.\d+))?(.*)$")
PARTIAL_RE = re.compile(
    r"\b(passing|parameters?|arguments?|calling\b.*\bwith|support for)\b", re.I)
SKIP_BLOCK_RE = re.compile(
    r"^(\s*)\.\. (index|toctree|tabularcolumns|testsetup|testcleanup|"
    r"moduleauthor|sectionauthor|include|literalinclude|highlight|"
    r"only|raw|_[^:]+):")
DIRECTIVE_LABELS = {
    "versionadded": "Added in version", "versionchanged": "Changed in version",
    "deprecated": "Deprecated since version",
    "deprecated-removed": "Deprecated since version",
    "versionremoved": "Removed in version",
}


def clean(text: str) -> str:
    text = re.sub(r":[\w:.-]+:`([^`<]*?)\s*<[^>]*>`", r"\1", text)
    text = re.sub(r":[\w:.-]+:`[!~]?([^`]*)`", r"\1", text)
    text = re.sub(r"`([^`<]+?)\s*<[^>]*>`_+", r"\1", text)
    text = re.sub(r"``(.+?)``", r"\1", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"(?<![\w*])\*(\S[^*]*?)\*(?![\w*])", r"\1", text)
    text = re.sub(r"\.\. ([\w-]+)::", lambda m: m.group(1).capitalize() + ":", text)
    text = re.sub(r"^\s*:[\w-]+:.*$", "", text, flags=re.M)
    return re.sub(r"\s+", " ", text).strip()


def slugify(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def is_heading(lines, i) -> bool:
    if i + 1 >= len(lines):
        return False
    title, under = lines[i].rstrip(), lines[i + 1].rstrip()
    return (bool(title) and not title[0].isspace() and len(under) >= 3
            and set(under) <= HEADING_CHARS and len(set(under)) == 1
            and len(under) >= len(title) - 2 and not set(title) <= HEADING_CHARS)


def drop_skipped_blocks(lines):
    out, skip_indent = [], None
    for line in lines:
        if skip_indent is not None:
            if not line.strip() or len(line) - len(line.lstrip()) > skip_indent:
                continue
            skip_indent = None
        m = SKIP_BLOCK_RE.match(line) or COMMENT_RE.match(line)
        if m:
            skip_indent = len(m.group(1))
            continue
        out.append(line)
    return out


def split_page(lines):
    lines = drop_skipped_blocks(lines)
    module, cls, section = None, None, None
    cur = {"title": "", "kind": "section", "name": None, "indent": 0,
           "section": None, "lines": []}
    out = [cur]
    open_objects = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if (line.strip() and set(line.strip()) <= HEADING_CHARS
                and len(set(line.strip())) == 1 and is_heading(lines, i + 1)):
            i += 1
            continue
        if is_heading(lines, i):
            section = clean(line.strip())
            cur = {"title": section, "kind": "section", "name": None,
                   "indent": 0, "section": section, "lines": []}
            out.append(cur)
            cls, open_objects = None, []
            i += 2
            continue
        m = MODULE_RE.match(line)
        if m:
            module = m.group(1)
        m = OBJECT_RE.match(line)
        if m:
            indent, kind, sig = len(m.group(1)), m.group(2), m.group(3).strip()
            kind = KIND_ALIASES.get(kind, kind)
            name = re.split(r"[(\s\[]", sig, maxsplit=1)[0]
            if cls and indent > cls[1] and "." not in name:
                name = f"{cls[0]}.{name}"
            if module and not name.startswith(module + ".") and kind != "method" \
                    or (module and kind == "method" and name.count(".") == 1
                        and not name.startswith(module + ".")):
                qualified = f"{module}.{name}"
            else:
                qualified = name
            cur = {"title": sig, "kind": kind, "name": qualified,
                   "indent": indent, "section": section, "lines": []}
            out.append(cur)
            open_objects = [o for o in open_objects if o["indent"] < indent] + [cur]
            cur["parent"] = open_objects[-2]["name"] if len(open_objects) > 1 else None
            if kind in ("class", "exception"):
                cls = (name, indent)
            elif cls and indent <= cls[1]:
                cls = None
            i += 1
            continue
        if line.strip() and cur["kind"] != "section":
            ind = len(line) - len(line.lstrip())
            if ind <= cur["indent"]:
                outer = [o for o in open_objects if o["indent"] < ind]
                if outer:
                    cur = outer[-1]
                    open_objects = open_objects[:open_objects.index(cur) + 1]
        cur["lines"].append(line)
        i += 1
    return out


def about_other_module(detail: str, page_module) -> bool:
    if not page_module:
        return False
    words = detail.split()[:4]
    for m in re.finditer(r":(?:mod|ref):`[!~]?([^`<]+?)\s*(?:<[^>]*>)?`", " ".join(words)):
        if m.group(1).strip() != page_module:
            return True
    return False


def body_indent(p) -> int:
    if p["kind"] == "section":
        return 0
    for line in p["lines"]:
        if line.strip() and not line.strip().startswith(":"):
            return len(line) - len(line.lstrip())
    return p["indent"] + 3


def extract_versions(p, page_module=None):
    meta = {"added": None, "changed": [], "deprecated": None, "removed": None}
    own = body_indent(p)
    lines = p["lines"]
    for j, line in enumerate(lines):
        m = VERSION_RE.match(line)
        if not m:
            continue
        indent, kind, v1, v2, rest = len(m.group(1)), m.group(2), m.group(3), m.group(4), m.group(5)
        body = []
        for nxt in lines[j + 1:]:
            if nxt.strip() and len(nxt) - len(nxt.lstrip()) <= indent:
                break
            body.append(nxt)
        has_text = bool(rest.strip() or "".join(body).strip())
        detail = rest + " " + " ".join(body[:3])
        partial = (PARTIAL_RE.search(clean(detail))
                   or about_other_module(detail, page_module))
        if indent != own or (partial and kind != "versionchanged"):
            meta["changed"].append(v1)
        elif kind == "versionadded":
            if has_text:
                meta["changed"].append(v1)
            elif meta["added"] is None:
                meta["added"] = v1
        elif kind == "versionchanged":
            meta["changed"].append(v1)
        elif kind == "deprecated":
            meta["deprecated"] = v1
        elif kind == "deprecated-removed":
            meta["deprecated"], meta["removed"] = v1, v2
        elif kind == "versionremoved":
            meta["removed"] = v1
    meta["changed"] = sorted(set(meta["changed"]), key=vtuple)
    return meta


def render(p) -> str:
    out = []
    for line in p["lines"]:
        m = VERSION_RE.match(line)
        if m:
            label = DIRECTIVE_LABELS[m.group(2)]
            line = f"{label} {m.group(3)}."
            if m.group(4):
                line += f" Removed in version {m.group(4)}."
            line += " " + m.group(5)
        out.append(line)
    return clean("\n".join(out))


def chunks(words, size):
    for k in range(0, len(words), size):
        yield " ".join(words[k:k + size])


def passages_for_page(path: Path, doc_version: str, page: str, source: str):
    lines = path.read_text(encoding="utf-8").splitlines()
    page_module = next((m.group(1) for m in map(MODULE_RE.match, lines) if m), None)
    raw = list(split_page(lines))
    page_meta = None
    for n, p in enumerate(raw):
        body = render(p)
        if len(body) < 40:
            continue
        meta = extract_versions(p, page_module)
        if n == 0 or page_meta is None and p["kind"] == "section" and n == 1:
            page_meta = {k: meta[k] for k in ("added", "deprecated", "removed")}
        for k, v in (page_meta or {}).items():
            if meta[k] is None and source == "library":
                meta[k] = v
        anchor = p["name"] or slugify(p["title"])
        title = p["title"] or page.split("/")[-1]
        for c, text in enumerate(chunks(body.split(), MAX_WORDS)):
            yield {
                "id": f"{doc_version}/{page}#{anchor}/{n}.{c}",
                "doc_version": doc_version,
                "source": source,
                "page": page,
                "title": clean(title),
                "section": p["section"],
                "kind": p["kind"],
                "name": p["name"],
                "parent": p.get("parent"),
                "page_meta": page_meta if source == "library" else None,
                "url": DOCS_URL.format(version=doc_version, page=page)
                       + (f"#{anchor}" if anchor else ""),
                "text": text,
                **meta,
            }


def main():
    versions = sorted(VERSIONS, key=vtuple)
    lo, newest = vtuple(versions[0]), versions[-1]
    out, counts = [], {}
    for v in versions:
        for sub in ("library", "builtins", "tutorial"):
            source = "tutorial" if sub == "tutorial" else "library"
            for path in sorted((RAW / v / sub).glob("*.rst")):
                if path.stem in ("index",):
                    continue
                for psg in passages_for_page(path, v, f"{sub}/{path.stem}", source):
                    out.append(psg)
                    counts[(v, source)] = counts.get((v, source), 0) + 1
    for path in sorted((RAW / newest / "whatsnew").glob("3.*.rst"), key=lambda p: vtuple(p.stem)):
        if vtuple(path.stem) < lo:
            continue
        for psg in passages_for_page(path, newest, f"whatsnew/{path.stem}", "whatsnew"):
            psg["doc_version"] = path.stem
            out.append(psg)
            counts[(path.stem, "whatsnew")] = counts.get((path.stem, "whatsnew"), 0) + 1

    PASSAGES.parent.mkdir(parents=True, exist_ok=True)
    with PASSAGES.open("w", encoding="utf-8") as f:
        for psg in out:
            f.write(json.dumps(psg, ensure_ascii=False) + "\n")
    for (v, sub), n in sorted(counts.items(), key=lambda x: (vtuple(x[0][0]), x[0][1])):
        print(f"{v:>5} {sub:<9} {n:>6} passages")
    print(f"total {len(out)} passages -> {PASSAGES}")


if __name__ == "__main__":
    main()
