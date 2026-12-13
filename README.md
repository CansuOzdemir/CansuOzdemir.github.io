# cansuozdemir.github.io

Talks and slides, live at **https://cansuozdemir.github.io**.

## Add a new talk

1. On this repo's page, click **Add file → Upload files**.
2. Drag in a folder containing the deck's `index.html` (plus any images it uses).
   The folder name becomes the address: a folder `My-Talk-2027` is served at
   `https://cansuozdemir.github.io/My-Talk-2027/`.
3. Click **Commit changes**.

About a minute later the deck is live and listed on the home page, newest first.

## Venue, date and summary (optional)

Add a `talk.json` next to the deck's `index.html`:

```json
{
  "title": "Talk title",
  "venue": "Conference or seminar",
  "date": "2027-03-15",
  "summary": "One or two sentences."
}
```

`date` can be `2027`, `2027-03` or `2027-03-15`. Without `talk.json`, the title
comes from the deck's `<title>` and the date from when the folder was uploaded.

## Update or remove a talk

Upload a new `index.html` into the talk's folder to replace it, or delete the
folder to take the talk down.

The home page is generated from `site/template.html` by `site/build.py`
on every push (`.github/workflows/pages.yml`).
