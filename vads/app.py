import argparse
import html
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from vads.search import load, search

VERSIONS = ["3.8", "3.9", "3.10", "3.11", "3.12", "3.13"]
MODES = {"compare": "Compare baseline vs. version-aware",
         "rerank": "Version-aware: rerank (flag incompatible)",
         "filter": "Version-aware: filter (hide incompatible)",
         "baseline": "Baseline: text relevance only"}
EXAMPLES = [("split an iterable into batches of n items", "3.10"),
            ("parse a TOML configuration file", "3.10"),
            ("remove a prefix from a string", "3.8"),
            ("parse form data in a CGI script", "3.13")]
BADGE = {"ok": ("ok", "Available"), "deprecated": ("warn", "Deprecated"),
         "too_new": ("no", "Not available"), "removed": ("no", "Removed")}

CSS = """
*{box-sizing:border-box}
body{font-family:system-ui,-apple-system,Segoe UI,sans-serif;margin:0;background:#f6f7f9;color:#1d2330}
header{background:#1f3a5f;color:#fff;padding:18px 28px}
header h1{margin:0;font-size:20px}
header p{margin:4px 0 0;opacity:.8;font-size:14px}
main{max-width:1200px;margin:0 auto;padding:20px 28px}
form{display:flex;gap:10px;flex-wrap:wrap;align-items:center}
input[type=text]{flex:1 1 380px;padding:10px 12px;font-size:16px;border:1px solid #c5cad3;border-radius:6px}
select,button{padding:10px 12px;font-size:15px;border:1px solid #c5cad3;border-radius:6px;background:#fff}
button{background:#1f3a5f;color:#fff;border-color:#1f3a5f;cursor:pointer}
.examples{font-size:13px;margin:10px 0 18px;color:#5a6270}
.examples a{margin-right:12px;color:#1f5fa8}
.cols{display:grid;gap:20px}
.cols.two{grid-template-columns:1fr 1fr}
@media(max-width:900px){.cols.two{grid-template-columns:1fr}}
h2{font-size:15px;margin:6px 0 10px;color:#3a4352}
.card{background:#fff;border:1px solid #e1e4ea;border-left:4px solid #aab;border-radius:6px;padding:12px 14px;margin-bottom:10px}
.card.ok{border-left-color:#2e8b57}.card.warn{border-left-color:#d49a00}.card.no{border-left-color:#c0392b}
.card a.title{font-weight:600;color:#1f5fa8;text-decoration:none;font-size:15px}
.meta{font-size:12px;color:#6a7280;margin:4px 0 6px}
.badge{display:inline-block;font-size:12px;font-weight:600;padding:2px 8px;border-radius:10px;margin-right:6px}
.badge.ok{background:#e3f4ea;color:#1e6b41}.badge.warn{background:#fdf1d6;color:#8a6300}.badge.no{background:#fbe3e0;color:#9b2a1f}
.why{font-size:13px;color:#3a4352}
.snippet{font-size:13px;color:#4a5260;margin-top:6px;line-height:1.45}
.empty{color:#6a7280;font-style:italic}
"""


def render_results(results, version):
    if not results:
        return '<p class="empty">No results.</p>'
    out = []
    for r in results:
        cls, label = BADGE[r["status"]]
        where = (f"What's New in Python {r['doc_version']}" if r["source"] == "whatsnew"
                 else f"Python {r['doc_version']} docs")
        text = r["text"][:300] + ("…" if len(r["text"]) > 300 else "")
        out.append(
            f'<div class="card {cls}">'
            f'<a class="title" href="{html.escape(r["url"])}" target="_blank">{html.escape(r["title"][:110])}</a>'
            f'<div class="meta">{html.escape(where)} · {html.escape(r["page"])}</div>'
            f'<span class="badge {cls}">{label}</span>'
            f'<span class="why">{html.escape(r["message"])}</span>'
            f'<div class="snippet">{html.escape(text)}</div></div>')
    return "\n".join(out)


def page(q="", version="3.10", mode="compare", body=""):
    vopts = "".join(f'<option{" selected" if v == version else ""}>{v}</option>' for v in VERSIONS)
    mopts = "".join(f'<option value="{m}"{" selected" if m == mode else ""}>{t}</option>'
                    for m, t in MODES.items())
    ex = "".join(f'<a href="/?q={html.escape(eq)}&v={ev}&m={mode}">{html.escape(eq)} ({ev})</a>'
                 for eq, ev in EXAMPLES)
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<title>Version-Aware Python Docs Search</title><style>{CSS}</style></head><body>
<header><h1>Version-Aware Python Documentation Search</h1>
<p>Search the official Python docs for answers that work in <em>your</em> Python version.</p></header>
<main><form method="get" action="/">
<input type="text" name="q" value="{html.escape(q)}" placeholder="Ask a question, e.g. parse a TOML file" autofocus>
<label>Python <select name="v">{vopts}</select></label>
<select name="m">{mopts}</select>
<button type="submit">Search</button></form>
<div class="examples">Try: {ex}</div>
{body}</main></body></html>"""


class Handler(BaseHTTPRequestHandler):
    passages = bm25 = None

    def do_GET(self):
        url = urlparse(self.path)
        if url.path != "/":
            self.send_error(404)
            return
        params = parse_qs(url.query)
        q = params.get("q", [""])[0].strip()[:300]
        version = params.get("v", ["3.10"])[0]
        mode = params.get("m", ["compare"])[0]
        if version not in VERSIONS:
            version = "3.10"
        if mode not in MODES:
            mode = "compare"
        body = ""
        if q:
            run = lambda m: search(q, self.passages, self.bm25, 5, version, m)
            if mode == "compare":
                body = ('<div class="cols two">'
                        f'<div><h2>Baseline (text relevance only)</h2>{render_results(run("baseline"), version)}</div>'
                        f'<div><h2>Version-aware (Python {version})</h2>{render_results(run("rerank"), version)}</div>'
                        '</div>')
            else:
                body = (f'<div class="cols"><div><h2>{html.escape(MODES[mode])} — Python {version}</h2>'
                        f'{render_results(run(mode), version)}</div></div>')
        data = page(q, version, mode, body).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *args): 
        pass


def main():
    ap = argparse.ArgumentParser(description='Step 5: a small web interface (standard library only).')
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args()
    print("loading index ...")
    Handler.passages, Handler.bm25 = load()
    print(f"open http://localhost:{args.port}  (Ctrl+C to stop)")
    ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
