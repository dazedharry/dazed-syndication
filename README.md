# Dazed Syndication Library

A single page listing Dazed articles that international partners can publish.

- Page: `docs/index.html` (headline, standfirst, section, byline, date; plus a search box)
- Approved writers: `bylines.json`. An article enters the library only when every name in its byline is on the list. Edit the list to add or remove writers.
- Library: `docs/data/library.json`. It never expires. New approved articles are added hourly by `fetch_library.py`.
- Seed: `docs/data/seed.json` holds approved articles collected by Watch Tower from 18 Nov 2026. It is read once and merged into the library.
- Standfirst: the summary from Dazed's RSS feed.
- Galleries (`/gallery/`) and articles with no named byline are ignored.
- Run locally: `python fetch_library.py`, then `python -m http.server --directory docs`.
