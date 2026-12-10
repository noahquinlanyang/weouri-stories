#!/usr/bin/env python3
"""Build the public WeOuri story website from Supabase.

    python3 site/build.py [--out DIR] [--base https://stories.weouri.com]

Every published story in the `stories` table gets a page at /s/<slug>/ (its first language,
English when there is one) and /s/<slug>/<lang>/ for its other languages, with a title, summary
and cover photo for link previews. The home page lists the latest stories. Drafts never appear:
the build reads Supabase with the public (publishable) key, which can only see published rows.

The GitHub Actions workflow in site/github-workflow.yml runs this every 15 minutes and on demand,
so a story published in Studio shows up on the web shortly after.
"""
import argparse, datetime, html, json, os, pathlib, re, shutil, urllib.parse, urllib.request

SUPABASE = "https://oxwzfegbrsyphcjooigr.supabase.co"
PUBLISHABLE_KEY = "sb_publishable_h61GaG-3OyYmx3gnW5EE7A_hwgspGvY"  # public by design, read-only
HERE = pathlib.Path(__file__).resolve().parent
LANG_NAMES = {"en": "English", "ko": "한국어", "ja": "日本語"}
LANG_ORDER = ["en", "ko", "ja"]
UI = {
    "en": {"latest": "Latest stories", "read": "min read", "more": "More stories", "by": "By"},
    "ko": {"latest": "최신 이야기", "read": "분", "more": "다른 이야기", "by": ""},
    "ja": {"latest": "最新のストーリー", "read": "分", "more": "ほかのストーリー", "by": ""},
}


def fetch(table, query):
    url = f"{SUPABASE}/rest/v1/{table}?{urllib.parse.urlencode(query)}"
    req = urllib.request.Request(url, headers={"apikey": PUBLISHABLE_KEY, "Authorization": f"Bearer {PUBLISHABLE_KEY}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


# ---------- text ----------

def inline(text):
    """The stories' inline markdown: **bold**, *italic* / _italic_, [link](url). Everything else is escaped."""
    out, i = [], 0
    pattern = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)|\*\*(.+?)\*\*|\*(.+?)\*|(?<![\w])_(.+?)_(?![\w])", re.S)
    for m in pattern.finditer(text):
        out.append(html.escape(text[i:m.start()]))
        if m.group(1) is not None:
            href = m.group(2)
            if not re.match(r"^(https?:|mailto:)", href):
                href = "https://" + href
            out.append(f'<a href="{html.escape(href, quote=True)}" rel="noopener">{inline(m.group(1))}</a>')
        elif m.group(3) is not None:
            out.append(f"<strong>{inline(m.group(3))}</strong>")
        else:
            out.append(f"<em>{inline(m.group(4) or m.group(5))}</em>")
        i = m.end()
    out.append(html.escape(text[i:]))
    return "".join(out).replace("\n", "<br>")


def plain(text):
    return re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", re.sub(r"(\*\*|\*|__)", "", text or "")).strip()


def short(text, limit=200):
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def body(blocks):
    parts, lst = [], None
    def close():
        nonlocal lst
        if lst:
            parts.append(f"</{lst}>")
            lst = None
    for b in blocks:
        t = b.get("type")
        if t == "listItem":
            want = "ol" if b.get("ordered") else "ul"
            if lst != want:
                close()
                start = b.get("index") or 1
                parts.append(f'<ol start="{start}">' if want == "ol" and start != 1 else f"<{want}>")
                lst = want
            parts.append(f"<li>{inline(b.get('text') or '')}</li>")
            continue
        close()
        if t == "paragraph":
            if (b.get("text") or "").strip():
                parts.append(f"<p>{inline(b['text'])}</p>")
        elif t == "heading":
            level = min(max((b.get("level") or 2), 2), 4)
            parts.append(f"<h{level}>{inline(b.get('text') or '')}</h{level}>")
        elif t == "quote":
            parts.append(f"<blockquote>{inline(b.get('text') or '')}</blockquote>")
        elif t == "image" and b.get("uri"):
            size = f' width="{b["w"]}" height="{b["h"]}"' if b.get("w") and b.get("h") else ""
            cap = b.get("caption") or ""
            parts.append(f'<figure><img src="{html.escape(b["uri"], quote=True)}" alt="{html.escape(plain(cap), quote=True)}"'
                         f' loading="lazy"{size}>' + (f"<figcaption>{inline(cap)}</figcaption>" if cap else "") + "</figure>")
        elif t == "video":
            if b.get("youtube"):
                vid = html.escape(b["youtube"], quote=True)
                parts.append(f'<div class="video"><iframe src="https://www.youtube-nocookie.com/embed/{vid}" title="Video"'
                             f' loading="lazy" allow="encrypted-media; picture-in-picture" allowfullscreen></iframe></div>')
            elif b.get("url"):
                parts.append(f'<p><a href="{html.escape(b["url"], quote=True)}" rel="noopener">Watch the video</a></p>')
        elif t == "divider":
            parts.append("<hr>")
    close()
    return "\n".join(parts)


# ---------- pages ----------

def page(*, base, path, lang, title, description, image, content, alternates=()):
    url = base + path
    og_image = f'<meta property="og:image" content="{html.escape(image, quote=True)}">\n<meta name="twitter:card" content="summary_large_image">' if image else '<meta name="twitter:card" content="summary">'
    alt = "\n".join(f'<link rel="alternate" hreflang="{l}" href="{base}{p}">' for l, p in alternates)
    return f"""<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(description, quote=True)}">
<link rel="canonical" href="{url}">
{alt}
<meta property="og:site_name" content="WeOuri">
<meta property="og:type" content="article">
<meta property="og:title" content="{html.escape(title, quote=True)}">
<meta property="og:description" content="{html.escape(description, quote=True)}">
<meta property="og:url" content="{url}">
{og_image}
<link rel="icon" href="{base}/static/icon.png">
<link rel="apple-touch-icon" href="{base}/static/icon.png">
<link rel="stylesheet" href="{base}/static/style.css">
</head>
<body>
<header class="site"><a href="{base}/"><img src="{base}/static/logo.png" alt="WeOuri" class="logo"></a></header>
{content}
<footer class="site"><a href="{base}/">WeOuri</a> · fingerboard culture, made by the people in it · <a href="{base}/privacy/">Privacy</a> · <a href="{base}/community/">Community rules</a></footer>
</body>
</html>
"""


def nice_date(iso, lang):
    try:
        d = datetime.datetime.fromisoformat(iso.replace("Z", "+00:00")).date()
    except (ValueError, AttributeError):
        return ""
    if lang == "ko":
        return f"{d.year}년 {d.month}월 {d.day}일"
    if lang == "ja":
        return f"{d.year}年{d.month}月{d.day}日"
    return d.strftime("%B %-d, %Y")


def langs_of(story):
    present = [l for l in LANG_ORDER if l in story["locales"]] + [l for l in story["locales"] if l not in LANG_ORDER]
    return present


def story_path(story, lang=None):
    first = langs_of(story)[0]
    return f"/s/{story['slug']}/" if lang in (None, first) else f"/s/{story['slug']}/{lang}/"


def build(out, base):
    stories = fetch("stories", {"select": "id,slug,status,published_at,author,cover_uri,category_slug,locales",
                                "status": "eq.published", "order": "published_at.desc"})
    cats = {c["slug"]: c for c in fetch("story_categories", {"select": "slug,name,localized"})}

    if out.exists():
        shutil.rmtree(out)
    (out / "static").mkdir(parents=True)
    for f in (HERE / "static").iterdir():
        shutil.copy(f, out / "static" / f.name)
    (out / ".nojekyll").write_text("")

    for s in stories:
        langs = langs_of(s)
        alternates = [(l, story_path(s, l)) for l in langs]
        for lang in langs:
            loc = s["locales"][lang]
            ui = UI.get(lang, UI["en"])
            cat = cats.get(s.get("category_slug") or "")
            cat_name = ((cat.get("localized") or {}).get(lang) or cat["name"]) if cat else ""
            current = ' aria-current="page"'
            switch = "".join(
                f'<a href="{base}{p}"{current if l == lang else ""}>{LANG_NAMES.get(l, l)}</a>'
                for l, p in alternates) if len(langs) > 1 else ""
            meta = " · ".join(x for x in [html.escape(s.get("author") or ""), nice_date(s.get("published_at"), lang),
                                         (f"{loc['minutesToRead']} {ui['read']}" if lang == "en" else f"{loc['minutesToRead']}{ui['read']}") if loc.get("minutesToRead") else ""] if x)
            cover = s.get("cover_uri")
            first_block_img = next((b.get("uri") for b in loc.get("blocks", []) if b.get("type") == "image"), None)
            hero = f'<img class="cover" src="{html.escape(cover, quote=True)}" alt="">' if cover and cover != first_block_img else ""
            # Older stories' summaries repeat the opening paragraphs; show a summary only when it adds something.
            excerpt = plain(loc.get("excerpt"))
            opening = plain(" ".join(b.get("text") or "" for b in (loc.get("blocks") or [])[:4] if b.get("type") == "paragraph"))
            show_dek = excerpt and len(excerpt) <= 220 and excerpt[:40] not in opening
            content = f"""<article>
<p class="kicker">{html.escape(cat_name)}</p>
<h1>{inline(loc.get('title') or '')}</h1>
{f'<p class="dek">{inline(loc.get("excerpt") or "")}</p>' if show_dek else ''}
<p class="meta">{meta}</p>
{f'<nav class="langs">{switch}</nav>' if switch else ''}
{hero}
<div class="body">
{body(loc.get('blocks') or [])}
</div>
</article>"""
            path = story_path(s, lang)
            target = out / path.strip("/")
            target.mkdir(parents=True, exist_ok=True)
            (target / "index.html").write_text(page(
                base=base, path=path, lang=lang, title=f"{plain(loc.get('title'))} · WeOuri",
                description=short(plain(loc.get("excerpt"))) or "A story from WeOuri", image=cover,
                content=content, alternates=alternates))

    cards = []
    for s in stories:
        loc = s["locales"][langs_of(s)[0]]
        cover = s.get("cover_uri")
        img = f'<img src="{html.escape(cover, quote=True)}" alt="" loading="lazy">' if cover else ""
        cards.append(f'<a class="card" href="{base}{story_path(s)}">{img}<span class="t">{inline(loc.get("title") or "")}</span>'
                     f'<span class="d">{inline(loc.get("excerpt") or "")}</span></a>')
    (out / "index.html").write_text(page(
        base=base, path="/", lang="en", title="WeOuri · Stories",
        description="Stories about fingerboarding: the makers, collectors, riders and designers behind the little hobby.",
        image=stories[0].get("cover_uri") if stories else None,
        content=f'<main><h1 class="home">{UI["en"]["latest"]}</h1><div class="grid">{"".join(cards)}</div></main>'))
    (out / "404.html").write_text(page(base=base, path="/404.html", lang="en", title="Not found · WeOuri",
                                       description="", image=None,
                                       content=f'<main><h1 class="home">This story isn\'t here</h1><p><a href="{base}/">See all stories</a></p></main>'))
    for slug, title, about in [("privacy", "Privacy policy", "What the WeOuri app and website collect, why, and how to delete it."),
                               ("community", "Community rules", "The rules for sharing collections in the WeOuri app's Community.")]:
        (out / slug).mkdir()
        (out / slug / "index.html").write_text(page(
            base=base, path=f"/{slug}/", lang="en", title=f"{title} · WeOuri", description=about, image=None,
            content=(HERE / "pages" / f"{slug}.html").read_text().replace('href="/', f'href="{base}/')))
    urls = [base + "/", base + "/privacy/", base + "/community/"] + [base + story_path(s, l) for s in stories for l in langs_of(s)]
    (out / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                     + "".join(f"<url><loc>{html.escape(u)}</loc></url>\n" for u in urls) + "</urlset>\n")
    print(f"Built {len(stories)} stories ({len(urls) - 3} story pages + privacy and community rules) into {out} for {base}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(HERE / "dist"))
    ap.add_argument("--base", default=os.environ.get("SITE_BASE", "https://stories.weouri.com"))
    a = ap.parse_args()
    build(pathlib.Path(a.out), a.base.rstrip("/"))
