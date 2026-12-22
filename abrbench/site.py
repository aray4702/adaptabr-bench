"""Build the project website (GitHub Pages) from the Markdown docs.

    .venv/bin/python -m abrbench.site [--out docs]

Pages are generated from README.md, RESULTS.md and ALGORITHMS.md, so the site
never drifts from the docs: rebuild it whenever they change. Charts are the
PNGs in results/. Standard library only.

Links to other files in the repository point to GitHub; links between the
three documents (and their #anchors) stay on the site.
"""

from __future__ import annotations

import argparse
import html
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO_URL = "https://github.com/aray4702/adaptabr-bench"
PAGES = {"README.md": "index.html", "RESULTS.md": "results.html", "ALGORITHMS.md": "algorithms.html"}
NAV = [("index.html", "Overview"), ("results.html", "Results"), ("algorithms.html", "Algorithms"),
       ("reproduce.html", "Reproduce")]


# ---- Markdown subset -> HTML -------------------------------------------------
class Slugger:
    """GitHub-style heading ids, with -1, -2 ... for repeats."""

    def __init__(self) -> None:
        self.seen: dict[str, int] = {}

    def __call__(self, text: str) -> str:
        plain = re.sub(r"<[^>]+>", "", text)
        slug = re.sub(r"[^\w\- ]", "", plain.lower()).replace(" ", "-")
        n = self.seen.get(slug, 0)
        self.seen[slug] = n + 1
        return slug if n == 0 else f"{slug}-{n}"


def slug_of(text: str) -> str:
    return Slugger()(text)


class Renderer:
    def __init__(self, source: str, out_dir: Path, assets: set[str]) -> None:
        self.source = source  # e.g. "RESULTS.md"
        self.out_dir = out_dir
        self.assets = assets
        self.slug = Slugger()
        self.toc: list[tuple[int, str, str]] = []

    # links and images
    def href(self, target: str) -> str:
        if re.match(r"^[a-z]+:", target) or target.startswith("#"):
            return target
        path, _, anchor = target.partition("#")
        frag = f"#{anchor}" if anchor else ""
        if path in PAGES:
            return PAGES[path] + frag
        if path.endswith((".png", ".svg", ".jpg")) and (ROOT / path).is_file():
            self.assets.add(path)
            return "assets/" + Path(path).name
        kind = "tree" if (ROOT / path).is_dir() else "blob"
        return f"{REPO_URL}/{kind}/main/{path.rstrip('/')}{frag}"

    def inline(self, text: str) -> str:
        codes: list[str] = []

        def keep_code(m):
            codes.append(f"<code>{html.escape(m.group(1))}</code>")
            return f"\x00{len(codes) - 1}\x00"

        text = re.sub(r"`([^`]+)`", keep_code, text)
        text = html.escape(text, quote=False)
        text = re.sub(r"!\[([^\]]*)\]\(([^)\s]+)\)",
                      lambda m: f'<img src="{self.href(m.group(2))}" alt="{m.group(1)}" loading="lazy">', text)
        text = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)",
                      lambda m: f'<a href="{self.href(m.group(2))}">{m.group(1)}</a>', text)
        text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
        text = re.sub(r"(?<![\w*])\*([^*\s][^*]*?)\*(?![\w*])", r"<em>\1</em>", text)
        return re.sub(r"\x00(\d+)\x00", lambda m: codes[int(m.group(1))], text)

    # blocks
    def blocks(self, lines: list[str]) -> str:
        out, i = [], 0
        while i < len(lines):
            line = lines[i]
            s = line.strip()
            if not s:
                i += 1
                continue
            if s.startswith("```"):
                j = i + 1
                while j < len(lines) and not lines[j].strip().startswith("```"):
                    j += 1
                indent = len(line) - len(line.lstrip())
                code = "\n".join(l[indent:] if l[:indent].strip() == "" else l for l in lines[i + 1:j])
                out.append(f"<pre><code>{html.escape(code)}</code></pre>")
                i = j + 1
                continue
            m = re.match(r"^(#{1,4})\s+(.*)$", s)
            if m:
                level, text = len(m.group(1)), self.inline(m.group(2))
                hid = self.slug(m.group(2))
                if level in (2, 3) or (level == 1 and self.source == "RESULTS.md"):
                    self.toc.append((level, hid, re.sub(r"<[^>]+>", "", text)))
                out.append(f'<h{level} id="{hid}"><a class="anchor" href="#{hid}">#</a>{text}</h{level}>')
                i += 1
                continue
            if s.startswith("<"):
                j = i
                while j < len(lines) and lines[j].strip():
                    j += 1
                out.append("\n".join(lines[i:j]))
                i = j
                continue
            if s.startswith("|"):
                j = i
                while j < len(lines) and lines[j].strip().startswith("|"):
                    j += 1
                out.append(self.table([l.strip() for l in lines[i:j]]))
                i = j
                continue
            if re.match(r"^([-*]|\d+\.)\s+", s):
                html_list, i = self.list_block(lines, i)
                out.append(html_list)
                continue
            j = i
            para = []
            while j < len(lines) and lines[j].strip() and not re.match(r"^(#{1,4}\s|```|\||([-*]|\d+\.)\s)",
                                                                         lines[j].strip()):
                para.append(lines[j].strip())
                j += 1
            out.append(f"<p>{self.inline(' '.join(para))}</p>")
            i = j
        return "\n".join(out)

    def list_block(self, lines: list[str], i: int) -> tuple[str, int]:
        first = lines[i]
        base = len(first) - len(first.lstrip())
        ordered = bool(re.match(r"^\s*\d+\.", first))
        items: list[list[str]] = []
        while i < len(lines):
            line = lines[i]
            ind = len(line) - len(line.lstrip())
            m = re.match(r"^(\s*)([-*]|\d+\.)\s+(.*)$", line)
            if m and ind == base and bool(re.match(r"\d+\.", m.group(2))) == ordered:
                items.append([" " * (ind + len(m.group(2)) + 1) + m.group(3)])
                i += 1
                continue
            if not line.strip():
                # blank line: the list continues if the next non-blank line is indented or another item
                k = i
                while k < len(lines) and not lines[k].strip():
                    k += 1
                if k < len(lines) and (len(lines[k]) - len(lines[k].lstrip()) > base or
                                       re.match(r"^\s*([-*]|\d+\.)\s", lines[k]) and
                                       len(lines[k]) - len(lines[k].lstrip()) == base):
                    items[-1].append("")
                    i += 1
                    continue
                break
            if ind > base:
                items[-1].append(line)
                i += 1
                continue
            break
        tag = "ol" if ordered else "ul"
        body = []
        for item in items:
            # dedent the item's lines by the content indent of its first line
            content_ind = len(item[0]) - len(item[0].lstrip())
            ded = [l[content_ind:] if l[:content_ind].strip() == "" else l.lstrip() for l in item]
            inner = self.blocks(ded)
            if inner.count("<p>") == 1 and inner.startswith("<p>") and inner.endswith("</p>"):
                inner = inner[3:-4]
            body.append(f"<li>{inner}</li>")
        start = ""
        if ordered:
            n = int(re.match(r"^\s*(\d+)\.", first).group(1))
            start = f' start="{n}"' if n != 1 else ""
        return f"<{tag}{start}>" + "".join(body) + f"</{tag}>", i

    def table(self, rows: list[str]) -> str:
        def split(r: str) -> list[str]:
            # GitHub tables allow an escaped pipe (\\|) inside a cell.
            parts = re.split(r"(?<!\\)\|", r.strip().strip("|"))
            return [c.strip().replace("\\|", "|") for c in parts]
        cells = [split(r) for r in rows]
        head, body = cells[0], cells[2:]
        thead = ""
        if any(c for c in head):  # a header row of empty cells is a layout trick: drop it
            thead = "<thead><tr>" + "".join(f"<th>{self.inline(c)}</th>" for c in head) + "</tr></thead>"
        trs = "".join("<tr>" + "".join(f"<td>{self.inline(c)}</td>" for c in r) + "</tr>" for r in body)
        return f'<div class="table-wrap"><table>{thead}<tbody>{trs}</tbody></table></div>'


# ---- pages -------------------------------------------------------------------
CSS = """
:root{--ink:#191919;--ink2:#5f5f5f;--line:#e4e4e4;--bg:#fff;--soft:#f6f7f9;--accent:#1f6fd1;--code:#f2f3f5}
@media (prefers-color-scheme:dark){:root{--ink:#ececec;--ink2:#a8a8a8;--line:#333;--bg:#141414;--soft:#1d1d1f;
--accent:#6aa8ff;--code:#232326}}
*{box-sizing:border-box}html{scroll-padding-top:72px}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",
Roboto,Helvetica,Arial,sans-serif}
a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}
header.top{position:sticky;top:0;z-index:5;background:var(--bg);border-bottom:1px solid var(--line)}
header.top .in{max-width:1240px;margin:0 auto;display:flex;align-items:center;gap:22px;padding:10px 24px}
header.top .brand{display:flex;align-items:center;gap:10px;font-weight:700;color:var(--ink)}
header.top img{width:28px;height:28px}header.top nav{display:flex;gap:18px;flex-wrap:wrap}
header.top nav a{color:var(--ink2);font-weight:500}header.top nav a.on{color:var(--ink)}
header.top .gh{margin-left:auto;color:var(--ink2)}
.wrap{max-width:1240px;margin:0 auto;display:grid;grid-template-columns:240px minmax(0,1fr);gap:40px;padding:28px 24px 80px}
aside.toc{position:sticky;top:76px;align-self:start;max-height:calc(100vh - 96px);overflow:auto;font-size:14px}
aside.toc a{display:block;color:var(--ink2);padding:3px 0}aside.toc a.l3{padding-left:14px;font-size:13px}
aside.toc a.l1{font-weight:600;color:var(--ink);margin-top:10px}
main{min-width:0}main h1{font-size:30px;line-height:1.25;margin:8px 0 16px}
main h2{font-size:23px;margin:44px 0 12px;padding-top:6px;border-top:1px solid var(--line)}
main h3{font-size:18px;margin:30px 0 8px}main h4{font-size:16px;margin:22px 0 6px}
h1 .anchor,h2 .anchor,h3 .anchor,h4 .anchor{float:left;margin-left:-20px;width:20px;opacity:0;color:var(--ink2)}
h1:hover .anchor,h2:hover .anchor,h3:hover .anchor,h4:hover .anchor{opacity:1}
.table-wrap{overflow-x:auto;margin:14px 0 20px}
table{border-collapse:collapse;font-size:14px;font-variant-numeric:tabular-nums}
th,td{border-bottom:1px solid var(--line);padding:6px 12px;text-align:left;vertical-align:top}
th{background:var(--soft);font-weight:600}tbody tr:hover{background:var(--soft)}
code{background:var(--code);padding:1px 5px;border-radius:4px;font-size:.9em}
pre{background:var(--code);padding:14px 16px;border-radius:8px;overflow-x:auto;font-size:13.5px;line-height:1.5}
pre code{background:none;padding:0}
main img{max-width:100%;height:auto;border-radius:8px;background:#fff;border:1px solid var(--line);margin:8px 0}
main img[width]{border:none;background:none}
li{margin:4px 0}li>ul,li>ol{margin:4px 0}
.hero{display:flex;gap:22px;align-items:center;margin:10px 0 18px}.hero img{width:84px;height:84px;border:none;background:none}
.hero p{margin:4px 0;color:var(--ink2);font-size:17px}
.cards{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;margin:22px 0 8px}
.card{border:1px solid var(--line);border-radius:10px;padding:14px 16px;background:var(--soft)}
.card b{display:block;margin-bottom:4px}.card span{color:var(--ink2);font-size:14px}
footer{border-top:1px solid var(--line);color:var(--ink2);font-size:13px;text-align:center;padding:18px}
td code{white-space:nowrap}
@media (max-width:900px){.wrap{grid-template-columns:1fr}aside.toc{display:none}}
@media (max-width:560px){.cards{grid-template-columns:1fr}}
"""


def page(title: str, active: str, toc: list[tuple[int, str, str]], body: str) -> str:
    nav = "".join(f'<a href="{h}"{" class=on" if h == active else ""}>{t}</a>' for h, t in NAV)
    toc_html = "".join(f'<a class="l{lvl}" href="#{hid}">{html.escape(text)}</a>' for lvl, hid, text in toc)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)} · ABR test bench</title>
<meta name="description" content="Offline test bench comparing adaptive bitrate (ABR) algorithms across VOD, live and low-latency live.">
<link rel="icon" href="assets/icon.svg"><link rel="stylesheet" href="assets/style.css"></head>
<body><header class="top"><div class="in"><a class="brand" href="index.html"><img src="assets/icon.svg" alt="">
ABR test bench</a><nav>{nav}</nav><a class="gh" href="{REPO_URL}">GitHub ↗</a></div></header>
<div class="wrap"><aside class="toc">{toc_html}</aside><main>
{body}
</main></div><footer>Generated from the repository's Markdown docs by <code>abrbench/site.py</code>.
Results come from a simulator; see the Limits section of the results page. MIT licence.</footer></body></html>
"""


def split_sections(md: str) -> dict[str, str]:
    """README sections by '## ' heading (key '' = text before the first)."""
    parts, key, buf = {}, "", []
    for line in md.splitlines():
        if line.startswith("## "):
            parts[key] = "\n".join(buf)
            key, buf = line[3:].strip(), []
        else:
            buf.append(line)
    parts[key] = "\n".join(buf)
    return parts


def build(out: Path) -> list[Path]:
    if out.exists():
        shutil.rmtree(out)
    (out / "assets").mkdir(parents=True)
    assets: set[str] = {"assets/icon.svg"}
    written = []

    def render(source: str, text: str) -> Renderer:
        r = Renderer(source, out, assets)
        r.html = r.blocks(text.splitlines())
        return r

    readme = split_sections((ROOT / "README.md").read_text())
    intro = [l for l in readme[""].splitlines() if l.strip() and not l.startswith(("<img", "# "))]

    # Overview: hero, cards, the README's results section
    r = render("README.md", "## Comparison results\n" + readme["Comparison results"])
    hero = (f'<div class="hero"><img src="assets/icon.svg" alt=""><div><h1 id="abr-test-bench">ABR test bench</h1>'
            f'<p>{r.inline(" ".join(intro))}</p></div></div>')
    cards = ('<div class="cards">'
             '<a class="card" href="results.html"><b>Results</b><span>VOD baseline, the five-dimension test matrix, '
             'learned algorithms, training seeds, per-trace diagnosis, limits.</span></a>'
             '<a class="card" href="algorithms.html"><b>Algorithms</b><span>How each of the 11 algorithms decides, '
             'and how the learned ones are trained.</span></a>'
             '<a class="card" href="reproduce.html"><b>Reproduce</b><span>Install, run the matrix, retrain the '
             'models, code layout.</span></a>'
             f'<a class="card" href="{REPO_URL}"><b>Source code</b><span>Python, standard library for the '
             'simulator; MIT licence.</span></a></div>')
    (out / "index.html").write_text(page("Overview", "index.html", r.toc, hero + cards + r.html))
    written.append(out / "index.html")

    for source, name, title in (("RESULTS.md", "results.html", "Results"),
                                ("ALGORITHMS.md", "algorithms.html", "Algorithms")):
        r = render(source, (ROOT / source).read_text())
        (out / name).write_text(page(title, name, r.toc, r.html))
        written.append(out / name)

    repro = "\n".join(f"## {k}\n{readme[k]}" for k in ("Running it", "Layout", "Adding an algorithm",
                                                         "Reproducibility", "License") if k in readme)
    r = render("README.md", "# Reproduce\n" + repro)
    (out / "reproduce.html").write_text(page("Reproduce", "reproduce.html", r.toc, r.html))
    written.append(out / "reproduce.html")

    for a in sorted(assets):
        shutil.copy(ROOT / a, out / "assets" / Path(a).name)
    (out / "assets" / "style.css").write_text(CSS.strip() + "\n")
    (out / ".nojekyll").write_text("")
    return written


def check_links(out: Path) -> list[str]:
    """Broken local links and anchors in the built site."""
    problems = []
    ids = {p.name: set(re.findall(r'id="([^"]+)"', p.read_text())) for p in out.glob("*.html")}
    for p in out.glob("*.html"):
        for target in re.findall(r'(?:href|src)="([^"]+)"', p.read_text()):
            if re.match(r"^[a-z]+:", target):
                continue
            path, _, anchor = target.partition("#")
            dest = path or p.name
            if not (out / dest).exists():
                problems.append(f"{p.name}: missing {target}")
            elif anchor and dest.endswith(".html") and anchor not in ids.get(dest, set()):
                problems.append(f"{p.name}: missing anchor {target}")
    return problems


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(ROOT / "docs"))
    args = ap.parse_args()
    out = Path(args.out)
    pages = build(out)
    problems = check_links(out)
    print(f"Built {len(pages)} pages in {out}")
    for p in problems:
        print("  ", p)
    if problems:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
