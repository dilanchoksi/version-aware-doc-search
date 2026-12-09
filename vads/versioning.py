from vads.config import vtuple

FIELDS = ("added", "deprecated", "removed")


def norm_page(page: str) -> str:
    return page.replace("builtins/", "library/")


def feature_key(p: dict):
    if p["source"] == "whatsnew":
        return None
    if p["name"]:
        return ("api", p["name"])
    return ("section", norm_page(p["page"]), p["title"].lower())


def _earliest(a, b):
    if a is None:
        return b
    if b is None:
        return a
    return min(a, b, key=vtuple)


def merge_metadata(passages: list) -> None:
    features, pages, parents = {}, {}, {}
    for p in passages:
        key = feature_key(p)
        if p.get("parent") and p["name"]:
            parents[p["name"]] = p["parent"]
        if key is not None:
            f = features.setdefault(key, dict.fromkeys(FIELDS))
            for k in FIELDS:
                f[k] = _earliest(f[k], p[k])
        if p.get("page_meta"):
            pm = pages.setdefault(norm_page(p["page"]), dict.fromkeys(FIELDS))
            for k in FIELDS:
                pm[k] = _earliest(pm[k], p["page_meta"][k])
    done = set()

    def inherit(name, depth=0):
        key = ("api", name)
        if key in done or key not in features or depth > 10:
            return
        done.add(key)
        parent = parents.get(name) or name.rsplit(".", 1)[0]
        if parent != name and ("api", parent) in features:
            inherit(parent, depth + 1)
            for k in FIELDS:
                if features[key][k] is None:
                    features[key][k] = features[("api", parent)][k]

    for key in list(features):
        if key[0] == "api":
            inherit(key[1])
    for p in passages:
        key = feature_key(p)
        merged = dict(features[key]) if key else dict.fromkeys(FIELDS)
        for k, v in pages.get(norm_page(p["page"]), {}).items():
            if merged[k] is None:
                merged[k] = v
        p["feature"] = merged


def compatibility(p: dict, version: str) -> tuple:
    v = vtuple(version)
    if p["source"] == "whatsnew":
        release = p["doc_version"]
        if vtuple(release) > v:
            return "too_new", f"describes changes in Python {release}, newer than {version}"
        return "ok", f"describes changes in Python {release}"
    f = p["feature"]
    if f["added"] and vtuple(f["added"]) > v:
        return "too_new", f"added in Python {f['added']}, not available in {version}"
    if f["removed"] and vtuple(f["removed"]) <= v:
        return "removed", f"removed in Python {f['removed']}"
    if f["deprecated"] and vtuple(f["deprecated"]) <= v:
        msg = f"deprecated since Python {f['deprecated']}"
        if f["removed"]:
            msg += f", removed in {f['removed']}"
        return "deprecated", msg
    notes = []
    if f["added"]:
        notes.append(f"added in {f['added']}")
    if f["deprecated"]:
        notes.append(f"deprecated in {f['deprecated']}")
    if f["removed"]:
        notes.append(f"removed in {f['removed']}")
    msg = f"available in Python {version}"
    return "ok", msg + (f" ({'; '.join(notes)})" if notes else "")


def is_compatible(p: dict, version: str) -> bool:
    return compatibility(p, version)[0] in ("ok", "deprecated")


def doc_preference(doc_version: str, version: str) -> tuple:
    d, v = vtuple(doc_version), vtuple(version)
    return (0, tuple(-x for x in d)) if d <= v else (1, d)
