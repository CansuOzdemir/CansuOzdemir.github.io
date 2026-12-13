"""Build the site into _site/: copy every talk folder and generate the talks list.

A talk is any top-level folder containing index.html. Optional talk.json in the
folder sets title, venue, date (YYYY, YYYY-MM or YYYY-MM-DD) and summary.
Missing fields fall back to the deck's <title> and the folder's first commit date.
"""
import html
import json
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "_site"
SKIP = {"site", "_site", "node_modules"}
MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]


def first_commit_date(folder: Path) -> str:
    try:
        out = subprocess.run(
            ["git", "log", "--diff-filter=A", "--follow", "--format=%cs", "--", str(folder / "index.html")],
            cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
        return out[-1] if out else ""
    except Exception:
        return ""


def pretty_date(d: str) -> str:
    parts = d.split("-")
    try:
        if len(parts) == 3:
            return f"{int(parts[2])} {MONTHS[int(parts[1]) - 1]} {parts[0]}"
        if len(parts) == 2:
            return f"{MONTHS[int(parts[1]) - 1]} {parts[0]}"
    except (ValueError, IndexError):
        pass
    return d


def load_talk(folder: Path) -> dict:
    meta = {}
    meta_file = folder / "talk.json"
    if meta_file.exists():
        meta = json.loads(meta_file.read_text(encoding="utf-8-sig"))
    if not meta.get("title"):
        head = (folder / "index.html").read_text(encoding="utf-8", errors="ignore")[:200000]
        m = re.search(r"<title[^>]*>(.*?)</title>", head, re.S | re.I)
        meta["title"] = html.unescape(m.group(1).strip()) if m else folder.name.replace("-", " ")
    # Undated talks are ordered by upload date, but that date is not shown.
    meta["sort"] = meta.get("date") or first_commit_date(folder)
    meta["folder"] = folder.name
    return meta


def card(t: dict) -> str:
    e = lambda s: html.escape(s or "", quote=True)
    meta_line = " · ".join(x for x in [e(t.get("venue")), e(pretty_date(t.get("date", "")))] if x)
    parts = [f'      <li>\n        <a class="talk" href="{e(t["folder"])}/">']
    if meta_line:
        parts.append(f'          <div class="meta">{meta_line}</div>')
    parts.append(f'          <h3 class="title">{e(t["title"])}</h3>')
    if t.get("summary"):
        parts.append(f'          <p class="abstract">{e(t["summary"])}</p>')
    parts.append('          <span class="cta">View slides <span>→</span></span>\n        </a>\n      </li>')
    return "\n".join(parts)


def main() -> None:
    talks = [load_talk(p) for p in sorted(ROOT.iterdir())
             if p.is_dir() and not p.name.startswith(".") and p.name not in SKIP
             and (p / "index.html").exists()]
    talks.sort(key=lambda t: t.get("sort", ""), reverse=True)

    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    for t in talks:
        shutil.copytree(ROOT / t["folder"], OUT / t["folder"])
    template = (ROOT / "site" / "template.html").read_text(encoding="utf-8")
    (OUT / "index.html").write_text(template.replace("{{TALKS}}", "\n".join(card(t) for t in talks)), encoding="utf-8")
    (OUT / ".nojekyll").write_text("")
    print(f"Built {len(talks)} talk(s): " + ", ".join(t["folder"] for t in talks))


if __name__ == "__main__":
    main()
