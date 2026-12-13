"""Write talk.json for any talk folder that lacks one, using only the slides' own text.

Runs in GitHub Actions before the build. It sends the deck's visible text to
GitHub Models and asks for title, venue, date and a short summary, then checks
every field against the slide text:

- title and venue must appear in the slides (otherwise the venue is dropped and
  the title falls back to the deck's <title>);
- the date must be backed by a year and month found in the slides;
- every substantive word of the summary must occur in the slides. If not, the
  model is asked once more with the offending words; if it still fails, the
  card is published without a summary rather than with an invented one.

An existing talk.json is never touched, so a hand-written one always wins and
an edited summary is never overwritten.

Usage: python site/summarize.py            (needs GITHUB_TOKEN with models:read)
       python site/summarize.py --dry-run  (print results, write nothing)
"""
import html
import json
import os
import re
import sys
import unicodedata
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP = {"site", "_site", "node_modules"}
ENDPOINT = "https://models.github.ai/inference/chat/completions"
MODEL = os.environ.get("SUMMARY_MODEL", "openai/gpt-4.1")
MAX_CHARS = 30000
MONTHS = ["january", "february", "march", "april", "may", "june", "july",
          "august", "september", "october", "november", "december"]

# Words a summary may use without them appearing in the slides: grammar and
# neutral connectives only, nothing that carries mathematical content.
ALLOWED = set("""
a an the and or but nor so yet of in on at to for by with from into onto over under
as is are was were be been being it its this that these those there their them they
which who whom whose what when where why how than then also both each either neither
other another such same some any all more most less least many much few very only
just not no up down out about across along among around after before during through
between within without toward towards while whereas via per using used use given
one two three four five first second third last finally next well even still
starting ending ends leading leads lead led following follows comes come
we our us its how why
""".split())

SYSTEM = """You write the entry for one academic talk on a speaker's website.
You are given the visible text of the slides. Use ONLY information stated in that text.

Rules:
- Never add facts, results, methods, motivations, applications, names or terms that are not in the slides.
- Do not generalise, extrapolate or guess what the talk "is about" beyond what the slides say.
  A talk about addition must not be described as covering multiplication.
- Prefer the slides' own words and phrases. Do not paraphrase technical terms.
- Do not use framing words such as "talk", "presentation", "explores", "discusses", "introduces", "delves", "novel", "insights".
- If a field is not clearly stated in the slides, return an empty string for it.

Return a JSON object with exactly these keys:
- "title": the talk title exactly as on the title slide.
- "venue": the conference, seminar or event name exactly as written in the slides, or "".
- "date": "YYYY-MM-DD", "YYYY-MM" or "YYYY" only if written in the slides, else "".
- "summary": one or two sentences, at most 45 words, listing what the slides actually cover,
  in the order they cover it. Style example:
  "What a contraction of a Lie group is, how analytic contractions let us choose the contracted
  group, and İnönü's large group, motivated by the passage from Poincaré to Galilei symmetry."
"""


def fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.casefold())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return s.replace("ı", "i").replace("’", "'")


def slide_text(index_html: Path) -> str:
    raw = index_html.read_text(encoding="utf-8", errors="ignore")
    raw = re.sub(r"(?is)<(script|style|svg|math|template)\b.*?</\1>", " ", raw)
    raw = re.sub(r"(?is)<!--.*?-->", " ", raw)
    raw = re.sub(r"(?is)<br\s*/?>|</(p|div|li|h\d|section|tr)>", "\n", raw)
    text = html.unescape(re.sub(r"(?s)<[^>]+>", " ", raw))
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text).strip()
    return text[:MAX_CHARS]


def ask_model(token: str, text: str, feedback: str = "") -> dict:
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": "Slide text:\n\n" + text}]
    if feedback:
        messages.append({"role": "user", "content": feedback})
    body = json.dumps({"model": MODEL, "temperature": 0, "messages": messages,
                       "response_format": {"type": "json_object"}}).encode()
    req = urllib.request.Request(ENDPOINT, data=body, headers={
        "Authorization": f"Bearer {token}", "Content-Type": "application/json",
        "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        raw = r.read().decode("utf-8", errors="replace")
    try:
        content = json.loads(raw)["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError):
        raise RuntimeError(f"unexpected reply from GitHub Models: {raw[:200]!r}")
    return json.loads(content)


def words(s: str) -> list:
    return re.findall(r"[^\W\d_]+(?:['-][^\W\d_]+)*", fold(s))


def in_slides(word: str, folded_text: str) -> bool:
    if word in ALLOWED or len(word) <= 2:
        return True
    if re.search(r"(?<![^\W\d_])" + re.escape(word), folded_text):
        return True
    # tolerate inflection (group/groups, contract/contraction): shared stem of 5+ letters
    stem = word[:max(5, len(word) - 3)]
    return len(word) >= 5 and re.search(r"(?<![^\W\d_])" + re.escape(stem), folded_text) is not None


def unsupported(summary: str, folded_text: str) -> list:
    return sorted({w for part in words(summary) for w in part.split("-") if w and not in_slides(w, folded_text)})


def date_supported(date: str, folded_text: str) -> bool:
    m = re.fullmatch(r"(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?", date or "")
    if not m or m.group(1) not in folded_text:
        return False
    if m.group(2):
        month = MONTHS[int(m.group(2)) - 1]
        if month not in folded_text and month[:3] + " " not in folded_text \
                and not re.search(rf"{m.group(1)}[-/.]{m.group(2)}|{m.group(2)}[-/.]{m.group(1)}", folded_text):
            return False
    if m.group(3) and not re.search(rf"(?<!\d){int(m.group(3))}(?!\d)", folded_text):
        return False
    return True


def html_title(index_html: Path) -> str:
    head = index_html.read_text(encoding="utf-8", errors="ignore")[:200000]
    m = re.search(r"<title[^>]*>(.*?)</title>", head, re.S | re.I)
    return html.unescape(m.group(1).strip()) if m else index_html.parent.name.replace("-", " ")


def summarize(folder: Path, token: str) -> dict:
    text = slide_text(folder / "index.html")
    folded = fold(text)
    flat = re.sub(r"\s+", " ", folded)
    got = ask_model(token, text)
    bad = unsupported(got.get("summary", ""), folded)
    if bad:
        got2 = ask_model(token, text, "Your summary used words that do not appear in the slides: "
                         + ", ".join(bad) + ". Rewrite it using only what the slides say. "
                         "Return the full JSON object again.")
        bad2 = unsupported(got2.get("summary", ""), folded)
        got["summary"] = got2.get("summary", "") if not bad2 else ""
        if bad2:
            print(f"  {folder.name}: summary dropped, unsupported words: {', '.join(bad2)}")

    meta = {}
    title = (got.get("title") or "").strip()
    meta["title"] = title if title and re.sub(r"\s+", " ", fold(title)) in flat else html_title(folder / "index.html")
    venue = (got.get("venue") or "").strip()
    if venue and re.sub(r"\s+", " ", fold(venue)) in flat:
        meta["venue"] = venue
    date = (got.get("date") or "").strip()
    if date and date_supported(date, folded):
        meta["date"] = date
    if got.get("summary"):
        meta["summary"] = got["summary"].strip()
    meta["generated"] = "Written automatically from the slide text. Edit freely; this file is never overwritten."
    return meta


def main() -> None:
    dry = "--dry-run" in sys.argv
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        sys.exit("GITHUB_TOKEN is not set")
    folders = [p for p in sorted(ROOT.iterdir())
               if p.is_dir() and not p.name.startswith(".") and p.name not in SKIP
               and (p / "index.html").exists() and (dry or not (p / "talk.json").exists())]
    for folder in folders:
        try:
            meta = summarize(folder, token)
        except Exception as e:  # never block publishing the deck
            print(f"  {folder.name}: could not summarise ({e}); publishing without a summary")
            continue
        print(f"{folder.name}: {json.dumps(meta, ensure_ascii=False, indent=2)}")
        if not dry:
            (folder / "talk.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if not folders:
        print("Every talk already has a talk.json.")


if __name__ == "__main__":
    main()
