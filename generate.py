#!/usr/bin/env python3
"""Aggregate episode-by-episode DS9 / B5 podcasts into per-season RSS feeds
that interleave every podcast's coverage: all S1E1 takes, then all S1E2, etc.

Run: python3 generate.py   -> writes feeds/*.xml + feeds/index.html
Serve: (cd feeds && python3 -m http.server 8000)

ponytail: one file, stdlib only. Matching is by SxE code in the title when a
feed provides one, else by episode NAME looked up against TVmaze. New episodes
are picked up on each run.
"""
import json, re, sys, os, html, urllib.request, time
import xml.etree.ElementTree as ET
from email.utils import formatdate

ITUNES = "http://www.itunes.com/dtds/podcast-1.0.dtd"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "feeds")
UA = {"User-Agent": "Mozilla/5.0 podcast-aggregation/1.0"}


def fetch(url, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            return urllib.request.urlopen(req, timeout=30).read()
        except Exception as e:
            if i == tries - 1:
                print(f"  ! fetch failed {url}: {e}", file=sys.stderr)
                return None
            time.sleep(2)


# ---- canonical episode name -> (season, episode), from TVmaze (cached) ----
def normname(s):
    s = html.unescape(s).lower()
    s = re.sub(r"\bpart\s+(one|i|1)\b", "", s)
    s = re.sub(r"\bpart\s+(two|ii|2)\b", "", s)
    s = re.sub(r"[^a-z0-9]+", "", s)
    return s


def namemap(tvmaze_query, cache):
    path = os.path.join(HERE, cache)
    if os.path.exists(path):
        eps = json.load(open(path))
    else:
        data = fetch(f"https://api.tvmaze.com/singlesearch/shows?q={tvmaze_query}&embed=episodes")
        eps = [{"s": e["season"], "e": e["number"], "name": e["name"]}
               for e in json.loads(data)["_embedded"]["episodes"] if e["season"] >= 1]
        json.dump(eps, open(path, "w"))
    m = {}
    for e in eps:
        for key in (normname(e["name"]), normname(e["name"].split(",")[0])):
            m.setdefault(key, (e["s"], e["e"]))
    return m


# ---- per-source episode extractors: (title, desc) -> (season, ep) or None ----
def first_quoted(text):
    m = re.search(r'["““]([^"””]+)["””]', text or "")
    return m.group(1) if m else None


def by_name(nm, getname):
    def f(title, desc):
        cand = getname(title, desc)
        if not cand:
            return None
        return nm.get(normname(cand))
    return f


def re_sxe(pattern, show):
    rx = re.compile(pattern, re.I)
    def f(title, desc):
        m = rx.search(title)
        if not m:
            return None
        g = m.groupdict()
        if show is not None and g.get("show", show).upper() != show:
            return None
        return (int(g["s"]), int(g["e"]))
    return f


def build_sources():
    ds9 = namemap("star+trek+deep+space+nine", "tvmaze_ds9.json")
    b5 = namemap("babylon+5", "tvmaze_b5.json")

    return [
        # ---- DS9 ---- (multi=True: feed also covers other shows, so an unmapped
        #               item is only a DS9 extra if it actually mentions DS9)
        dict(name="The 7th Rule", series="DS9", multi=True, url="https://www.spreaker.com/show/3363497/episodes/feed",
             parse=re_sxe(r"\bDS9\s+(?P<s>\d+)[.](?P<e>\d+)", "DS9")),
        dict(name="The Greatest Generation", series="DS9", multi=True, url="https://feeds.acast.com/public/shows/69f118d4f8c66377375f9a45",
             parse=re_sxe(r"\((?P<show>\w+)\s*S(?P<s>\d+)E(?P<e>\d+)", "DS9")),
        dict(name="The Next Conversation", series="DS9", multi=True, url="https://rss.art19.com/star-trek-the-next-conversation",
             parse=re_sxe(r"\b(?P<show>DS9)\s*s(?P<s>\d+)e(?P<e>\d+)", "DS9")),
        dict(name="Newbie Star Trek", series="DS9", multi=True, url="https://newbiestartrek.libsyn.com/rss",
             parse=re_sxe(r"NST:\s*(?P<show>DS9)\b.*?Season\s*(?P<s>\d+),\s*Episode\s*(?P<e>\d+)", "DS9")),
        dict(name="Especially the Lies", series="DS9", url="https://anchor.fm/s/fe0b9ba0/podcast/rss",
             parse=by_name(ds9, lambda t, d: t.split(" - Star Trek Deep Space Nine")[0]
                           if "deep space nine" in (t or "").lower() else None)),
        dict(name="The Orb", series="DS9", url="https://feeds.captivate.fm/the-orb/",
             parse=by_name(ds9, lambda t, d: first_quoted(d))),
        # ---- B5 ----
        dict(name="Audio Guide to Babylon 5", series="B5", url="https://b5audioguide.com/?feed=podcast",
             parse=by_name(b5, lambda t, d: first_quoted(t))),
        dict(name="Babylon 5 For the First Time", series="B5", url="https://www.babylon5first.com/feed/podcast/",
             parse=by_name(b5, lambda t, d: t.split("|")[0] if "|" in (t or "") else t)),
        dict(name="A Dream Given Form", series="B5", url="https://feeds.megaphone.fm/WHYNOW3526957324",
             parse=re_sxe(r"\b(?P<s>\d+)x(?P<e>\d+)\b", None)),
        dict(name="The Last Best B5 Podcast", series="B5", url="https://feeds.simplecast.com/SmPTS9mg",
             parse=re_sxe(r"^\s*(?P<s>\d)(?P<e>\d\d)\b", None)),
        # Grey 17 publishes B5 + DS9 in one feed; take only its B5 side (its DS9
        # episodes duplicate Especially the Lies). Name is before the first " - ".
        dict(name="Grey 17", series="B5", multi=True, url="https://anchor.fm/s/a063ebd8/podcast/rss",
             parse=by_name(b5, lambda t, d: (t or "").split(" - ")[0])),
    ]


# extra items: season wraps / interviews / bonus. Anchor to a season (and to a
# position between clusters) when the title/desc says so; else send to an
# {series}-extras feed. Series-aware so a multi-show feed's other-show episodes
# don't get swept in.
SERIES_TOKEN = {"DS9": r"\bDS9\b|deep\s*space\s*nine", "B5": r"\bB5\b|babylon\s*5"}
EXTRA_SIGNAL = re.compile(
    r"\b(interview|q\s*&\s*a|q\s*and\s*a|wrap[\s-]?up|wrap|recap|retrospective|"
    r"review of season|season\s*\d+\s*(review|preview|wrap|recap)|bonus|mailbag|"
    r"feedback|aftershow|after[\s-]?show|commentary|deep dive|roundtable|behind the scenes|"
    r"live show|special edition|year in review)\b", re.I)


def classify_extra(title, desc, src):
    # only genuine specials (recaps/interviews/bonus), not mis-parsed or
    # other-show episodes. Signal must be in the TITLE.
    if not EXTRA_SIGNAL.search(title or ""):
        return None
    if src.get("multi") and not re.search(SERIES_TOKEN[src["series"]], f"{title} {desc}", re.I):
        return None  # other show in a multi-show feed
    # anchored to a specific episode -> just after that episode's cluster
    m = re.search(r"\bS(\d+)\s*E(\d+)\b|\bs(\d+)e(\d+)\b|season\s*(\d+),?\s*episode\s*(\d+)",
                  f"{title} {desc}", re.I)
    if m:
        g = [x for x in m.groups() if x]
        return (int(g[0]), int(g[1]) + 0.5)
    m = re.search(r"season\s*(\d+)", f"{title} {desc}", re.I)  # whole-season -> season end
    if m:
        return (int(m.group(1)), 998)
    return ("extras", 0)  # unanchored -> dedicated extras feed


# ---- parse a source feed into items ----
def text(el, tag):
    e = el.find(tag)
    return e.text if e is not None and e.text else ""


def parse_feed(src):
    raw = fetch(src["url"])
    if raw is None:
        return []
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as e:
        print(f"  ! xml parse {src['name']}: {e}", file=sys.stderr)
        return []
    items = []
    for it in root.iter("item"):
        title = text(it, "title")
        desc = text(it, "description") or text(it, f"{{{ITUNES}}}summary")
        loc = src["parse"](title, desc)
        kind = "ep"
        if not loc:
            loc = classify_extra(title, desc, src)
            kind = "extra"
        if not loc:
            continue
        enc = it.find("enclosure")
        if enc is None:
            continue
        s, e = loc
        items.append(dict(
            src=src["name"], series=src["series"], season=s, ep=e, kind=kind,
            title=html.unescape(title.strip()),
            desc=desc,
            audio=enc.get("url"), length=enc.get("length", "0"),
            mime=enc.get("type", "audio/mpeg"),
            duration=text(it, f"{{{ITUNES}}}duration"),
            guid=text(it, "guid") or enc.get("url"),
        ))
    return items


# ---- emit one RSS file per (series, season) ----
def esc(s):
    return html.escape(s or "", quote=False)


SERIES_NAME = {"DS9": "Star Trek: Deep Space Nine", "B5": "Babylon 5"}


def write_feed(series, season, items, base_url):
    items.sort(key=lambda x: (x["ep"], x["_srcorder"], x["title"]))
    is_extras = season == "extras"
    fname = f"{series.lower()}-{'extras' if is_extras else 's'+str(season)}.xml"
    chan_title = (f"{SERIES_NAME[series]} — Extras (recaps & interviews)" if is_extras
                  else f"{SERIES_NAME[series]} S{season} — Podcast Walkthrough")
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<rss version="2.0" xmlns:itunes="{ITUNES}">',
        "<channel>",
        f"<title>{esc(chan_title)}</title>",
        f"<link>{esc(base_url)}</link>",
        f"<description>Every podcast's episode-by-episode coverage of {esc(SERIES_NAME[series])} season {season}, "
        "interleaved: all takes on episode 1, then episode 2, and so on.</description>",
        "<language>en</language>",
        "<itunes:explicit>true</itunes:explicit>",
    ]
    # synthetic pubDates ascending => player "oldest first" == intended play order
    base = 946684800  # 2000-01-01
    for i, x in enumerate(items):
        pub = formatdate(base + i * 3600)
        if is_extras:
            tag = f"{series} extra"
        elif x["kind"] == "extra":
            tag = f"{series} S{season} extra"
        else:
            tag = f"{series} S{season}E{int(x['ep']):02d}"
        ititle = f"{tag} — {x['title']} · {x['src']}"
        parts += [
            "<item>",
            f"<title>{esc(ititle)}</title>",
            f"<itunes:episode>{int(x['ep'])}</itunes:episode>",
            f"<itunes:season>{0 if is_extras else season}</itunes:season>",
            f"<description><![CDATA[{x['desc']}]]></description>",
            f'<enclosure url="{esc(x["audio"])}" length="{esc(x["length"])}" type="{esc(x["mime"])}"/>',
            f"<guid isPermaLink=\"false\">{esc(series)}-{season}-{x['ep']}-{esc(x['guid'])}</guid>",
            f"<pubDate>{pub}</pubDate>",
        ]
        if x["duration"]:
            parts.append(f"<itunes:duration>{esc(x['duration'])}</itunes:duration>")
        parts.append("</item>")
    parts += ["</channel>", "</rss>"]
    open(os.path.join(OUT, fname), "w").write("\n".join(parts))
    return fname, len(items)


def main():
    base_url = (sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://localhost:8000")
    os.makedirs(OUT, exist_ok=True)
    sources = build_sources()
    all_items = []
    for order, src in enumerate(sources):
        got = parse_feed(src)
        for g in got:
            g["_srcorder"] = order
        all_items += got
        print(f"{src['name']:32} {len(got):4d} mapped episodes")

    # group by (series, season)
    groups = {}
    for x in all_items:
        groups.setdefault((x["series"], x["season"]), []).append(x)

    print("\nwriting feeds:")
    written = []
    skey = lambda kv: (kv[0][0], 99 if kv[0][1] == "extras" else int(kv[0][1]))
    for (series, season), items in sorted(groups.items(), key=skey):
        fname, n = write_feed(series, season, items, f"{base_url}/{fname_for(series,season)}")
        written.append((series, season, fname, n))
        print(f"  {fname:14} {n:4d} items")

    write_index(written, base_url)
    print(f"\n-> feeds/ ({len(written)} feeds). Serve: (cd feeds && python3 -m http.server 8000)")


def fname_for(series, season):
    return f"{series.lower()}-s{season}.xml"


def write_index(written, base_url):
    rows = "\n".join(
        f'<li><a href="{base_url}/{f}">{SERIES_NAME[s]} — Season {se}</a> ({n} episodes)</li>'
        for s, se, f, n in written)
    open(os.path.join(OUT, "index.html"), "w").write(
        f"<!doctype html><meta charset=utf-8><title>Podcast Walkthroughs</title>"
        f"<h1>Episode-by-episode podcast feeds</h1><ul>\n{rows}\n</ul>")


if __name__ == "__main__":
    main()
