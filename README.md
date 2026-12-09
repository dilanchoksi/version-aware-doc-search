# Version-Aware Documentation Search

CS410 Text Information Systems, Fall 2026, final project.
Team: Dilan Choksi (dchoksi2) and Ribhav Nagayach (ribhavn2).

- Tutorial video: https://mediaspace.illinois.edu/media/t/1_fihtpmk8
- Project proposal: https://textdata.org/submissions/6acc19dea8567d79c2f72422

Search results for Python questions often describe features that don't exist
in your Python version: added later, or already removed. This tool searches
the official Python docs and ranks results by relevance **and** compatibility
with the version you pick, labelling each result as available, deprecated, not
yet added, or removed.

```
$ python -m vads.search "split an iterable into batches of n items" --version 3.10 --mode baseline
1. [3.12 docs] batched(iterable, n)
   NO   added in Python 3.12, not available in 3.10

$ python -m vads.search "split an iterable into batches of n items" --version 3.10
1. [3.10 docs] Itertools Recipes
   OK   available in Python 3.10
```

## 1. Setup

Requires Python 3.9+ and git 2.25+. Standard library only, so nothing to
`pip install`.

```bash
git clone https://github.com/dilanchoksi/version-aware-doc-search
cd version-aware-doc-search
python -m vads.collect          # download docs for Python 3.8, 3.10, 3.12, 3.13 (~10 s)
python -m vads.build_passages   # build ~40,600 passages with version metadata (~5 s)
python -m vads.app              # web interface at http://localhost:8000
```

Use `python3` if that is your Python command. The first search builds and
caches the index in `data/index/` (~5 s); later searches are instant.

## 2. Usage

### Web interface

`python -m vads.app` (add `--port 9000` if 8000 is busy). Type a question,
pick your Python version (3.8–3.13) and a mode:

| Mode              | Behaviour                                              |
| ----------------- | ------------------------------------------------------ |
| Compare (default) | baseline and version-aware results side by side        |
| Rerank            | incompatible results pushed down, shown with a warning |
| Filter            | incompatible results hidden                            |
| Baseline          | text relevance only, version ignored                   |

Each result links to docs.python.org and is labelled **Available**,
**Deprecated** (still works), **Not available** (added later) or **Removed**,
with the reason.

### Command line

```bash
python -m vads.search "parse a TOML configuration file" --version 3.10              # rerank
python -m vads.search "parse a TOML configuration file" --version 3.10 --mode filter -k 10
```

Options: `--version/-v` (any of 3.8–3.13), `--mode/-m` (`baseline`, `filter`,
`rerank`; default `rerank` when a version is given, otherwise `baseline`),
`-k` (results, default 5).

### Evaluation

```bash
python -m vads.evaluate report   # print metrics, write eval/results.csv
python -m vads.evaluate pool     # add new top-5 results to eval/judgments.csv
python -m vads.evaluate judge    # label unjudged passages interactively
```

### Troubleshooting

| Problem                                  | Fix                                            |
| ---------------------------------------- | ---------------------------------------------- |
| `collect` fails with a git error         | Update git to 2.25+ and check your connection. |
| `FileNotFoundError: data/passages.jsonl` | Run `collect` and `build_passages` first.      |
| `Address already in use`                 | `python -m vads.app --port 9000`               |

## 3. Implementation

| File                     | Role                                               |
| ------------------------ | -------------------------------------------------- |
| `vads/config.py`         | indexed versions, release tags, paths              |
| `vads/collect.py`        | download `.rst` doc sources per version            |
| `vads/build_passages.py` | split docs into passages, extract version metadata |
| `vads/bm25.py`           | tokenizer and BM25 inverted index                  |
| `vads/versioning.py`     | merge version history, compatibility check         |
| `vads/search.py`         | baseline / filter / rerank search, CLI             |
| `vads/app.py`            | web interface                                      |
| `vads/evaluate.py`       | pooling, judging, metrics                          |

**Data collection.** For each version, a shallow sparse git checkout of the
CPython release tag (3.8.20, 3.10.22, 3.12.16, 3.13.18) fetches the
reStructuredText sources of the Library Reference (`Doc/library`,
`Doc/builtins`), Tutorial and What's New pages. The sources are used instead
of the HTML because they keep Sphinx's version directives.

**Passages and version metadata.** Each page is split into one passage per
section and per API object (`.. function::`, `.. class::`, ...), chunked at
300 words, with markup stripped and a link to the docs anchor. Each passage
stores two kinds of version information, which is the core idea of the
project:

- `doc_version`: which docs version the text came from;
- `added`, `deprecated`, `removed`, `changed`: when the _feature_ changed,
  read from `versionadded`, `versionchanged`, `deprecated`,
  `deprecated-removed` and `versionremoved` directives.

Directives are attached to the right feature by indentation (a stack of open
objects, so a class-level note after its methods goes to the class).
Module-level notes apply to the whole page. Notes about a detail, such as
"Passing None for s is deprecated", are recorded as `changed` so they don't
mark the whole feature.

**Baseline.** Okapi BM25 (k1 = 1.2, b = 0.75) over title, API name, section
and text. Tokens are lowercased, lightly stemmed and stopword-filtered;
dotted names like `os.path.join` are indexed whole and by part. Duplicate
passages across docs versions are collapsed to the newest copy.

**Version-aware search.**

1. **Merge history:** for each feature, take the earliest added, deprecated and
   removed versions found in any docs version. Members inherit from their
   class or module, so the 3.8 `cgi` page learns it is removed in 3.13.
2. **Check compatibility** with version _v_: added after _v_ → not available;
   removed by _v_ → removed; deprecated by _v_ → deprecated. Later changes are
   shown as notes ("deprecated in 3.11; removed in 3.13").
3. **Pick the closest docs copy** (newest not newer than _v_), so a 3.10 user
   reads the 3.10 text. Unindexed versions (3.9, 3.11) use the nearest older
   docs.
4. **Rank:** _filter_ drops unavailable and removed results; _rerank_
   multiplies the BM25 score by 1.0 (available), 0.8 (deprecated) or 0.3
   (incompatible), so a flagged result still tells the user a feature needs
   a newer Python.

**Web interface.** One file on the standard library's `http.server`; results
are rendered server-side with user input HTML-escaped.

## 4. Evaluation

20 questions (`eval/questions.csv`), each with a target version: 17 whose
obvious answer is unavailable in that version (e.g. TOML parsing on 3.10,
before `tomllib`) and 3 controls. The top 5 from all three systems were pooled
(189 passages) and each labelled for **relevance** (0–2) and **compatibility**
with the target version (`eval/judgments.csv`).

| System                | nDCG@5    | nDCG@5 (compatible only) | Incompatible@5 |
| --------------------- | --------- | ------------------------ | -------------- |
| Baseline (BM25)       | **0.741** | 0.290                    | 0.420          |
| Version-aware: filter | 0.329     | 0.345                    | 0.100          |
| Version-aware: rerank | 0.335     | **0.370**                | **0.080**      |

_nDCG@5 (compatible only)_ gives incompatible passages zero gain.
Per-question results are in `eval/results.csv`.

- Incompatible results in the top 5 fall from 42% to 8–10%.
- Relevance-only nDCG drops because the most relevant passage is often the
  new feature the user can't use (`tomllib`, `itertools.batched`).
- Compatible-only nDCG rises from 0.29 to 0.37. The gain is limited because
  many questions have no compatible standard-library answer.
- The automatic compatibility labels match the human labels on 92.1% of
  passages. Most misses are tutorial sections with no version note.

## 5. Team contributions

- **Dilan Choksi**: data collection, BM25 retrieval, web interface.
- **Ribhav Nagayach**: version metadata
  extraction, version-aware filtering and reranking.
- **Both**: evaluation question design, documentation and the tutorial
  presentation.
