from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RAW = DATA / "raw"
PASSAGES = DATA / "passages.jsonl"

VERSIONS = {
    "3.8": "v3.8.20",
    "3.10": "v3.10.22",
    "3.12": "v3.12.16",
    "3.13": "v3.13.18",
}

DOC_DIRS = ["Doc/library", "Doc/builtins", "Doc/tutorial", "Doc/whatsnew"]

REPO_URL = "https://github.com/python/cpython.git"
DOCS_URL = "https://docs.python.org/{version}/{page}.html"


def vtuple(v: str) -> tuple:
    return tuple(int(x) for x in v.split(".")[:2])
