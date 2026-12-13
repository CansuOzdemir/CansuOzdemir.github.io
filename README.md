# cansuozdemir.github.io

Talks and slides, live at **https://cansuozdemir.github.io**.

## Add a new talk

1. On this repo's page, click **Add file → Upload files**.
2. Drag in a folder containing the deck's `index.html` (plus any images it uses).
   The folder name becomes the address: a folder `My-Talk-2027` is served at
   `https://cansuozdemir.github.io/My-Talk-2027/`.
3. Click **Commit changes**.

About a minute later the deck is live and listed on the home page, newest first.

## Venue, date and summary

These are filled in automatically. When a talk folder has no `talk.json`, the
publish step reads the slide text, asks Claude for the title, venue, date and
a short summary, and saves the result as the folder's `talk.json`. This needs
one of two repository secrets (Settings → Secrets and variables → Actions):

- `CLAUDE_CODE_OAUTH_TOKEN`: uses a Claude plan such as Pro. Create it by
  running `claude setup-token` in a terminal. It lasts about a year; when it
  expires, run the command again and replace the secret.
- `ANTHROPIC_API_KEY`: an API key from console.anthropic.com, billed per use.
  Used instead of the token when both are set.

Without either, talks are still published, just without a summary.

It is restricted to what the slides say: every substantive word of the summary
must occur in the slides, the venue and title must appear verbatim, and the
date must be written on the slides. If the summary fails that check twice, the
talk is listed without one rather than with an invented one. A field the slides
don't state is left out.

To correct anything, edit that `talk.json` on GitHub. It is never overwritten.
To skip the automatic step, upload your own `talk.json` with the deck:

```json
{
  "title": "Talk title",
  "venue": "Conference or seminar",
  "date": "2027-03-15",
  "summary": "One or two sentences."
}
```

`date` can be `2027`, `2027-03` or `2027-03-15`. Without a date, the talk is
sorted by when its folder was uploaded, and no date is shown.

## Update or remove a talk

Upload a new `index.html` into the talk's folder to replace it, or delete the
folder to take the talk down.

The home page is generated from `site/template.html` by `site/build.py`, and
summaries by `site/summarize.py`, on every push (`.github/workflows/pages.yml`).
