#!/usr/bin/env python3
"""The Amae handbook: README and docs/ as HTML pages next to the labs.

    python3 web/tools/handbook.py <repo> <dist>

The pages are the repository's own documents, in English and in Russian,
converted as they are: nothing is retold. Links between them are rewritten
to the HTML pages; links to other files of the repository go to GitHub.
Anchors follow GitHub's rule, so a link like tutorial.md#5-trust-promises-and-bonds
keeps working.
"""
from __future__ import annotations

import html
import pathlib
import re
import sys
import unicodedata

import markdown

REPO_URL = "https://github.com/tym83/amae/blob/main/"

# (page, source in English, source in Russian, title, title in Russian)
PAGES = [
    ("overview", "README.md", "README.ru.md", "Overview", "Обзор"),
    ("paradigm", "docs/paradigm.md", "docs/paradigm.ru.md", "Reconciling relationships", "Согласование отношений"),
    ("tutorial", "docs/tutorial.md", "docs/tutorial.ru.md", "Learning Amae", "Учебник Amae"),
    ("reference", "docs/reference.md", "docs/reference.ru.md", "Amae reference", "Справочник Amae"),
]

UI = {
    "en": {"contents": "Contents", "labs": "Labs in the browser", "other": "Русский", "home": "Handbook",
           "lead": "Amae is a programming language in which computation happens between souls. "
                   "This handbook is the project's documentation; the labs let you write and run "
                   "Amae programs right here, in the browser."},
    "ru": {"contents": "Содержание", "labs": "Лабораторные в браузере", "other": "English", "home": "Справочник",
           # TODO ru: the lead paragraph of the Russian front page
           "lead": ""},
}


def slugify(value: str, separator: str = "-") -> str:
    """GitHub's anchor rule: lower case, punctuation dropped, spaces to hyphens."""
    value = unicodedata.normalize("NFKC", value).strip().lower()
    value = re.sub(r"[^\w\- ]", "", value, flags=re.UNICODE)
    return value.replace(" ", separator)


def target(href: str, source: str, lang: str) -> str:
    """Where a link of a document should lead in the handbook."""
    if re.match(r"^[a-z]+:", href) or href.startswith("#"):
        return href
    path, _, anchor = href.partition("#")
    base = pathlib.PurePosixPath(source).parent
    resolved = pathlib.PurePosixPath(*[p for p in (base / path).parts])
    parts: list[str] = []
    for p in resolved.parts:
        if p == "..":
            if parts:
                parts.pop()
        elif p != ".":
            parts.append(p)
    rel = "/".join(parts)
    for page, en, ru, _, _ in PAGES:
        if rel in (en, ru):
            other = rel == ru and lang == "en"
            prefix = "ru/" if other else ("../" if rel == en and lang == "ru" else "")
            return f"{prefix}{page}.html" + (f"#{anchor}" if anchor else "")
    return REPO_URL + rel + (f"#{anchor}" if anchor else "")


def convert(text: str, source: str, lang: str) -> str:
    md = markdown.Markdown(extensions=["fenced_code", "tables", "toc", "sane_lists"],
                           extension_configs={"toc": {"slugify": slugify}})
    body = md.convert(text)

    def fix(m: re.Match) -> str:
        return f'href="{html.escape(target(html.unescape(m.group(1)), source, lang), quote=True)}"'
    return re.sub(r'href="([^"]*)"', fix, body)


def frame(lang: str, title: str, body: str, nav: str) -> str:
    up = "../" if lang == "ru" else ""
    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)} · Amae</title>
<link rel="stylesheet" href="{up}style.css">
</head>
<body class="handbook">
<header class="top"><a class="brand" href="{up}{'ru/' if lang == 'ru' else ''}index.html">Amae</a>{nav}</header>
<main class="doc">
{body}
</main>
</body>
</html>
"""


def nav(lang: str, here: str) -> str:
    up = "../" if lang == "ru" else ""
    items = []
    for page, _, _, en_title, ru_title in PAGES:
        t = ru_title if lang == "ru" else en_title
        cls = ' class="here"' if page == here else ""
        items.append(f'<a{cls} href="{page}.html">{html.escape(t)}</a>')
    items.append(f'<a href="{up}lab.html">{html.escape(UI[lang]["labs"])}</a>')
    if lang == "en":
        items.append(f'<a class="lang" href="ru/{here}.html">{UI["en"]["other"]}</a>')
    else:
        items.append(f'<a class="lang" href="../{here}.html">{UI["ru"]["other"]}</a>')
    return '<nav>' + "".join(items) + "</nav>"


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit("usage: handbook.py <repo> <dist>")
    repo, dist = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
    (dist / "ru").mkdir(parents=True, exist_ok=True)
    written = 0
    for lang in ("en", "ru"):
        out = dist if lang == "en" else dist / "ru"
        cards = []
        for page, en, ru, en_title, ru_title in PAGES:
            source = en if lang == "en" else ru
            text = (repo / source).read_text(encoding="utf-8")
            title = ru_title if lang == "ru" else en_title
            (out / f"{page}.html").write_text(
                frame(lang, title, convert(text, source, lang), nav(lang, page)), encoding="utf-8")
            written += 1
            cards.append(f'<li><a href="{page}.html">{html.escape(title)}</a></li>')
        up = "../" if lang == "ru" else ""
        cards.append(f'<li><a href="{up}lab.html">{html.escape(UI[lang]["labs"])}</a></li>')
        lead = UI[lang]["lead"]
        body = (f"<h1>Amae</h1>\n" + (f"<p>{html.escape(lead)}</p>\n" if lead else "<!-- TODO ru: lead paragraph -->\n")
                + f"<h2>{UI[lang]['contents']}</h2>\n<ul class=\"cards\">{''.join(cards)}</ul>")
        (out / "index.html").write_text(frame(lang, UI[lang]["home"], body, nav(lang, "overview")),
                                        encoding="utf-8")
        written += 1
    print(f"  {written} handbook pages")


if __name__ == "__main__":
    main()
