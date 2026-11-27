"""Capture the public WordPress site into the GitHub Pages publishing folder."""

import concurrent.futures
from collections import Counter
from html import escape
from html.parser import HTMLParser
from pathlib import Path
import re
import sys
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "https://thecelticcompass.com"
HOSTS = {"thecelticcompass.com", "www.thecelticcompass.com"}
PREFIX = "/celticcompass"
CACHE = ROOT / "work" / "capture"
PUBLISH = ROOT / "docs"
SITEMAPS = ("page-sitemap.xml", "post-sitemap.xml")
HTML_ATTRIBUTES = {"href", "src", "action", "poster", "data-src", "data-href", "data-lazy-src"}
ARCHIVE = re.compile(r"(?:/(?:category|tag|author|review)/[^/]+(?:/[^/]+)*|/(?:[^/]+/)*page/\d+)/?")
EXTRA_PAGES = {"/appointment/", "/my-personal-psalm-of-thanks/"}


def fetch(url, mime):
    request = Request(url, headers={"User-Agent": "CelticCompassStaticMigration/1.0"})
    for attempt in range(3):
        try:
            with urlopen(request, timeout=25) as response:
                if mime not in response.headers.get_content_type():
                    raise ValueError(f"Unexpected content type at {response.url}")
                return response.read()
        except OSError:
            if attempt == 2:
                raise


def output_path(path):
    parts = path.strip("/").split("/")
    if any(part in {".", ".."} or "\\" in part or ":" in part for part in parts):
        raise ValueError(f"Unsafe URL path {path}")
    return Path(*parts) / "index.html"


def capture(path):
    target = CACHE / output_path(path)
    if not target.exists():
        data = fetch(ORIGIN + path, "html")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return target.read_text(encoding="utf-8")


class Document(HTMLParser):
    def __init__(self, source, path, routes=None):
        super().__init__(convert_charrefs=False)
        self.source = source
        self.url = ORIGIN + path
        self.routes = routes
        self.links = set()
        self.forms = 0
        self.offsets = [0] + [match.end() for match in re.finditer("\\n", source)]
        self.edits = []
        self.feed(source)
        self.close()

    def address(self, value, navigation=False):
        if not value or value.startswith(("#", "data:")):
            return value
        parsed = urlsplit(urljoin(self.url, value))
        if parsed.hostname not in HOSTS or parsed.scheme not in {"https", "http"}:
            return value
        path = parsed.path.rstrip("/") + "/"
        if navigation and not parsed.query:
            self.links.add(path)
            if self.routes is not None and path in self.routes:
                return PREFIX + path + (f"#{parsed.fragment}" if parsed.fragment else "")
        return parsed.geturl()

    def tag(self, name, attributes, ending):
        fixed = []
        values = dict(attributes)
        search = name == "form" and (values.get("method") or "get").lower() == "get" and any(
            "search" in (values.get(key) or "").lower() for key in ("class", "role", "id")
        )
        form = name == "form" and not search
        changed = form
        if form:
            self.forms += 1
        for key, value in attributes:
            if form and key in {"hidden", "inert", "style"}:
                continue
            if value is None:
                fixed.append(key)
                continue
            original_value = value
            if key in HTML_ATTRIBUTES:
                value = self.address(value, name in {"a", "area"} and key == "href")
            elif key in {"srcset", "data-srcset", "data-lazy-srcset"} and "data:" not in value:
                value = ", ".join(
                    " ".join([self.address(candidate.split()[0]), *candidate.split()[1:]])
                    for candidate in value.split(",") if candidate.strip()
                )
            elif key == "style":
                value = re.sub(
                    r"""url\((['"]?)([^)'"]+)\1\)""",
                    lambda match: f"url('{self.address(match[2].strip())}')",
                    value,
                )
            fixed.append(f'{key}="{escape(value, quote=True)}"')
            changed |= value != original_value
        if search and "action" not in values:
            fixed.append(f'action="{ORIGIN}/"')
            changed = True
        if self.routes is None or not changed:
            return
        if form:
            replacement = (
                f'<p><a href="{escape(self.url, quote=True)}">Continue on the original site</a></p>'
                + '<form hidden inert style="display:none!important" '
                + " ".join(fixed) + ending
            )
        else:
            replacement = "<" + name + (" " + " ".join(fixed) if fixed else "") + ending
        line, column = self.getpos()
        start = self.offsets[line - 1] + column
        original = self.get_starttag_text()
        self.edits.append((start, start + len(original), replacement))

    def handle_starttag(self, tag, attrs):
        self.tag(tag, attrs, ">")

    def handle_startendtag(self, tag, attrs):
        self.tag(tag, attrs, " />")

    def render(self):
        chunks = []
        end = 0
        for start, stop, replacement in self.edits:
            chunks.extend((self.source[end:start], replacement))
            end = stop
        chunks.append(self.source[end:])
        return "".join(chunks)


def run():
    required = set()
    for name in SITEMAPS:
        sitemap = ROOT / "work" / "site-source" / name
        if not sitemap.exists():
            sitemap.parent.mkdir(parents=True, exist_ok=True)
            sitemap.write_bytes(fetch(f"{ORIGIN}/{name}", "xml"))
        for node in ElementTree.parse(sitemap).findall("./{*}url/{*}loc"):
            url = urlsplit(node.text)
            if url.hostname in HOSTS:
                required.add(url.path)
    required.add("/")
    routes = {}
    failures = {}
    pending = required
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        while pending:
            print(f"Capturing {len(pending)} pages", flush=True)
            jobs = {pool.submit(capture, path): path for path in sorted(pending)}
            found = set()
            for job in concurrent.futures.as_completed(jobs):
                path = jobs[job]
                try:
                    source = job.result()
                except (OSError, ValueError) as error:
                    failures[path] = str(error)
                    continue
                routes[path.rstrip("/") + "/"] = source
                found.update(Document(source, path).links)
            pending = {
                path for path in found
                if path in EXTRA_PAGES or (ARCHIVE.fullmatch(path) and not path.endswith("/feed/"))
            }
            pending.difference_update(routes, failures)
    if failures:
        for path, error in sorted(failures.items()):
            print(f"{path}: {error}", file=sys.stderr)
    if required.intersection(failures):
        raise SystemExit("A sitemap page failed to download. Rerun to retry using the cache.")
    summary = Counter()
    for path, source in sorted(routes.items()):
        document = Document(source, path, routes)
        target = PUBLISH / output_path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(document.render(), encoding="utf-8", newline="\n")
        summary["forms"] += document.forms
    (PUBLISH / ".nojekyll").touch()
    print(f"Built {len(routes)} routes with {summary['forms']} form links to WordPress.")


if __name__ == "__main__":
    run()
