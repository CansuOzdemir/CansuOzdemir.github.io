"""Write talk.json for any talk folder that lacks one, using only the slides' own text.

Runs in GitHub Actions before the build. It sends the deck's visible text to
Claude and asks for title, venue, date and a short summary, then checks every
field against the slide text:

- title and venue must appear in the slides (otherwise the venue is dropped and
  the title falls back to the deck's <title>);
- the date must be backed by a year and month found in the slides;
- every substantive word of the summary must occur in the slides. If not, the
  model is asked once more with the offending words; if it still fails, the
  card is published without a summary rather than with an invented one.

An existing talk.json is never touched, so a hand-written one always wins and
an edited summary is never overwritten.

If a talk can't be summarised (no key, API error, refusal), no talk.json is
written, so the next push tries again; the deck is published either way.

Usage: python site/summarize.py            (needs ANTHROPIC_API_KEY; skips if unset)
       python site/summarize.py --dry-run  (print results, write nothing)
"""
import html
import json
import os
import re
import sys
import unicodedata
from pathlib import Path

import anthropic
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent
SKIP = {"site", "_site", "node_modules"}
MODEL = os.environ.get("SUMMARY_MODEL", "claude-opus-5-5")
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


class TalkEntry(BaseModel):
    title: str
    venue: str
    date: str
    summary: str


def ask_model(client, text: str, previous: dict | None = None, feedback: str = "") -> dict:
    messages = [{"role": "user", "content": "Slide text:\n\n" + text}]
    if previous is not None:
        messages += [{"role": "assistant", "content": json.dumps(previous, ensure_ascii=False)},
                     {"role": "user", "content": feedback}]
    response = client.beta.messages.parse(
        model=MODEL,
        max_tokens=4000,
        system=SYSTEM,
        messages=messages,
        output_config={"effort": "medium"},
        output_format=TalkEntry,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    if response.stop_reason == "refusal" or response.parsed_output is None:
        raise RuntimeError(f"no usable answer (stop_reason={response.stop_reason})")
    return response.parsed_output.model_dump()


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


def summarize(folder: Path, client) -> dict:
    text = slide_text(folder / "index.html")
    folded = fold(text)
    flat = re.sub(r"\s+", " ", folded)
    got = ask_model(client, text)
    bad = unsupported(got.get("summary", ""), folded)
    if bad:
        got2 = ask_model(client, text, got, "Your summary used words that do not appear in the slides: "
                         + ", ".join(bad) + ". Rewrite it using only what the slides say, "
                         "in the slides' own words. Return all four fields again.")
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
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("ANTHROPIC_API_KEY is not set; skipping automatic summaries.")
        return
    client = anthropic.Anthropic()
    folders = [p for p in sorted(ROOT.iterdir())
               if p.is_dir() and not p.name.startswith(".") and p.name not in SKIP
               and (p / "index.html").exists() and (dry or not (p / "talk.json").exists())]
    for folder in folders:
        try:
            meta = summarize(folder, client)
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
