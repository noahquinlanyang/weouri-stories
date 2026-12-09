# WeOuri story website

Public pages for every published story, so links shared from the apps open in any browser.

- `build.py` reads published stories from Supabase (public key, read-only) and writes static pages:
  `/` (latest stories), `/s/<slug>/` (first language) and `/s/<slug>/<lang>/` (other languages),
  each with a title, summary and cover photo for link previews, plus `sitemap.xml`.
- `.github/workflows/pages.yml` rebuilds and publishes it with GitHub Pages every 15 minutes.
- The apps share `https://stories.weouri.com/s/<slug>/` (`SiteConfig.base` on iOS, `SITE_BASE` on Android).

This folder is published as its own public repository (GitHub Pages is free for public repositories):

    git subtree push --prefix site stories main

Preview locally: `python3 site/build.py --out /tmp/site --base http://localhost:8787` then
`python3 -m http.server 8787 --directory /tmp/site`.
