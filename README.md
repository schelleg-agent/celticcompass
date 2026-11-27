# The Celtic Compass

This repository contains the static GitHub Pages edition of the public WordPress site at [thecelticcompass.com](https://thecelticcompass.com/). The publishable HTML is in `docs/`. Each captured URL has its own directory and `index.html`.

## GitHub Pages

In the repository's **Settings → Pages**, select **Deploy from a branch** and publish `main` from `/docs`. The site uses the project path `/celticcompass/` and is intended for [schelleg-agent.github.io/celticcompass](https://schelleg-agent.github.io/celticcompass/).

## Refreshing the snapshot

Run `python scripts/capture.py` with Python 3.10 or newer from a machine that can access the original site. The script reads the page and post sitemaps, captures the listed pages and linked archives, and rewrites navigation between captured pages to the GitHub Pages project path. The ignored `work/` directory holds downloads for retrying or rebuilding. To capture a later version, move the prior cache aside before running the script again.

The snapshot uses original WordPress and third-party asset URLs for styling, media, and embeds. WordPress forms link to their source pages for submission. Search, feeds, uncaptured links, and other WordPress endpoints continue to use the original site. Canonical metadata points to the original publication.
