# Podcast walkthrough feeds (DS9 & Babylon 5)

Aggregates episode-by-episode podcasts into **one RSS feed per season** that
interleaves every podcast's coverage: all takes on S1E1, then S1E2, and so on.
Audio streams from the original podcast hosts.

## Feeds

After Pages deploys, subscribe to (replace with your Pages URL):

- `https://USER.github.io/REPO/ds9-s1.xml` … `ds9-s7.xml`, `ds9-extras.xml`
- `https://USER.github.io/REPO/b5-s1.xml` … `b5-s5.xml`, `b5-extras.xml`
- `https://USER.github.io/REPO/` — index of all feeds

Set your podcast app to **play oldest-first** — pubDates are synthesized in
intended play order.

## How it works

`generate.py` (Python stdlib only) fetches each source feed, maps every item to
`(series, season, episode)` — by an `SxE` code in the title when present, else by
episode **name** matched against [TVmaze](https://www.tvmaze.com/api) (cached in
`tvmaze_*.json`). Extras (interviews/recaps/roundtables) are detected by keyword
and slotted between clusters, or collected into an `-extras` feed.

```bash
python3 generate.py https://USER.github.io/REPO   # writes feeds/
```

## Hosting

`.github/workflows/refresh.yml` regenerates and deploys to GitHub Pages daily
(and on push / manual dispatch). **One-time setup:** repo Settings → Pages →
Source = **GitHub Actions**.

## Adding a podcast

Add a `dict(...)` to `build_sources()` in `generate.py`. Set `series`, the feed
`url`, and a `parse` function — reuse `re_sxe(pattern, show)` for feeds with an
`SxE` code, or `by_name(map, getname)` for feeds that name the episode. Mark
`multi=True` if the feed also covers other shows.
