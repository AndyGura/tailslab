# Builds the format docs website (GitHub Pages, `.github/workflows/docs-site.yml`) from the Markdown specs
# `generate_resource_doc.py` writes to `resources/`. One page per game, one page per block of a game (the file
# formats titled by their file names, for search engines), the other `resources/*.md` (compressions, colours) as
# pages of their own, a sitemap. Links between the specs become links between the pages, links to the repository's
# files GitHub links.
#
# Run `python generate_docs_site.py` after `generate_resource_doc.py`; the site is written to `site/` (preview:
# `python -m http.server -d site`). `site-hash.txt` holds a hash of the other files: the workflow publishes the site
# only when it differs from the published one.

import argparse
import hashlib
import html
import json
import os
import posixpath
import re
import shutil
from dataclasses import dataclass, field

from markdown_it import MarkdownIt

SITE_URL = 'https://andygura.github.io/tailslab/'
REPO_URL = 'https://github.com/AndyGura/tailslab'
KOFI_URL = 'https://ko-fi.com/andygura'
DOCS_DIR = 'resources'
ASSETS = {
    'style.css': 'docs_site/style.css',
    'favicon.ico': 'frontend/src/favicon.ico',
    'tailslab-256.png': 'icons/tailslab-256.png',
}
HASH_FILE = 'site-hash.txt'
HOME_TITLE = 'Need for Speed file formats'

HEADING = re.compile(r'^(#{1,3}) \*\*(.+?)\*\* #{1,3}$')
SIZE_LINE = re.compile(r'^#### \*\*Size\*\*: (.*) bytes ####$')
DESCRIPTION_LINE = re.compile(r'^#### \*\*Description\*\*: (.*) ####$')
GAME_LIST_ITEM = re.compile(r'^- \[.*\]\((\w+\.md)\)$')
ISSUE_NOTE = re.compile(r'Did not find what you need.*?\[issue\]\([^)]*\)', re.DOTALL)
BLOCK_LINK = re.compile(r'\[[^\]]*\]\(#([\w-]+)\)')
FIELD_NAME = re.compile(r'^\| [^|]* \| \*\*(\w+)\*\* \|')
# a backslash escapes ASCII punctuation only (CommonMark): `cars\<car>\geomdata.ini`
ESCAPED = re.compile(r'\\([!-/:-@\[-`{-~])')
# inline HTML the specs use; any other tag-like text (an unescaped `<car>`) is shown as text
ALLOWED_INLINE_HTML = re.compile(r'</?(br|sup|sub|b|i|em|strong|code|details|summary)\s*/?>', re.IGNORECASE)


@dataclass
class FileEntry:
    """A paragraph of a game's file list: the files (by name) and the block they are read as"""

    names: list
    label: str
    markdown: str
    block: str


@dataclass
class Block:
    name: str
    slug: str
    category: str
    size: str = ''
    description: str = ''
    table: str = ''
    files: list = field(default_factory=list)
    references: list = field(default_factory=list)
    referenced_by: list = field(default_factory=list)

    @property
    def file_names(self):
        return list(dict.fromkeys(name for entry in self.files for name in entry.names))

    @property
    def file_label(self):
        labels = {entry.label for entry in self.files}
        return labels.pop() if len(labels) == 1 else None

    @property
    def field_names(self):
        return [m.group(1) for line in self.table.split('\n') if (m := FIELD_NAME.match(line))]


@dataclass
class Game:
    md_name: str
    slug: str
    name: str
    updated: str
    files_markdown: str
    file_entries: list
    blocks: dict


@dataclass
class Note:
    md_name: str
    slug: str
    title: str
    markdown: str


def read_doc(md_name):
    with open(os.path.join(DOCS_DIR, md_name), 'r', encoding='utf-8') as f:
        return f.read()


def slug_of(md_name):
    return md_name.removesuffix('.md').lower().replace('_', '-')


def plain_text(markdown):
    text = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', markdown)
    text = ALLOWED_INLINE_HTML.sub(' ', text)
    text = text.replace('**', '').replace('`', '')
    text = ESCAPED.sub(r'\1', text)
    return re.sub(r'\s+', ' ', text).strip()


def shorten(text, length):
    if len(text) <= length:
        return text
    return text[: length - 1].rsplit(' ', 1)[0].rstrip(',;:') + '…'


def first_sentence(text):
    return shorten(re.split(r'(?<=[a-z0-9)])(?<!e\.g)(?<!i\.e)\. ', text, maxsplit=1)[0].rstrip('.'), 140)


def github_slug(text):
    return re.sub(r'[^\w\- ]', '', plain_text(text).lower()).replace(' ', '-')


def file_name(bold_text):
    """`GameData/CarModel/\\<car\\>/car.viv: carp.txt` -> `carp.txt`, `\\*.FRD` -> `FRD`; None if not a file name"""
    text = ESCAPED.sub(r'\1', bold_text)
    if '.' not in text and '*' not in text:
        return None
    text = re.split(r'[/\\]|: ', text)[-1]
    if text.startswith('*.'):
        return text[2:]
    return text.lstrip('*')


def file_label(paragraph):
    """The words after the file names a paragraph starts with: `**\\*.FRD** main track file. ...` -> `main track file`"""
    leading = re.match(r'^(?:\*\*.+?\*\*(?:, | / | and )?)+\s*', paragraph)
    if not leading or not file_name(re.match(r'\*\*(.+?)\*\*', paragraph).group(1)):
        return None
    label = re.split(r'\.(?:\s|$)|[(:;,\[`]|\*\*', paragraph[leading.end() :], maxsplit=1)[0]
    label = plain_text(label)
    return label if label and len(label) <= 60 else None


def parse_file_entries(files_markdown, blocks):
    entries = []
    for paragraph in re.split(r'\n\s*\n', files_markdown):
        paragraph = paragraph.strip()
        link = BLOCK_LINK.search(paragraph)
        if not paragraph.startswith('**') or not link or link.group(1) not in blocks:
            continue
        head = paragraph[: link.start()]
        names = [name for bold in re.findall(r'\*\*(.+?)\*\*', head) if (name := file_name(bold))]
        if names:
            entries.append(FileEntry(list(dict.fromkeys(names)), file_label(paragraph), paragraph, link.group(1)))
    return entries


def parse_game(md_name):
    text = read_doc(md_name)
    lines = text.split('\n')
    name = HEADING.match(lines[0]).group(2).removesuffix(' file specs')
    updated = re.search(r'^\*Last time updated: (\d{4}-\d{2}-\d{2})', text, re.MULTILINE).group(1)
    info_start = lines.index('# **Info by file extensions** #')
    blocks_start = lines.index('# **Block specs** #')
    files_markdown = ISSUE_NOTE.sub('', '\n'.join(lines[info_start + 1 : blocks_start])).strip()
    blocks = {}
    category = None
    block = None
    table_lines = []
    for line in lines[blocks_start + 1 :] + ['## **end** ##']:
        if m := SIZE_LINE.match(line):
            block.size = m.group(1)
        elif m := DESCRIPTION_LINE.match(line):
            block.description = m.group(1)
        elif m := HEADING.match(line):
            if block:
                block.table = '\n'.join(table_lines)
            table_lines = []
            if len(m.group(1)) == 2:
                category, block = m.group(2), None
            elif len(m.group(1)) == 3:
                if not re.fullmatch(r'\w+', m.group(2)):
                    raise ValueError(f'{md_name}: unexpected block heading {line!r}')
                # GitHub's anchors: names differing in case only get -1, -2...
                slug = m.group(2).lower()
                slug = next(s for i in range(len(blocks) + 1) if (s := f'{slug}-{i}' if i else slug) not in blocks)
                block = Block(m.group(2), slug, category)
                blocks[block.slug] = block
        elif line.strip():
            if not block:
                raise ValueError(f'{md_name}: text outside of a block: {line!r}')
            table_lines.append(line)
    for block in blocks.values():
        targets = BLOCK_LINK.findall(block.description + '\n' + block.table)
        block.references = [slug for slug in dict.fromkeys(targets) if slug in blocks and slug != block.slug]
        for slug in block.references:
            blocks[slug].referenced_by.append(block.slug)
    file_entries = parse_file_entries(files_markdown, blocks)
    for entry in file_entries:
        blocks[entry.block].files.append(entry)
    return Game(md_name, slug_of(md_name), name, updated, files_markdown, file_entries, blocks)


def parse_note(md_name):
    markdown = read_doc(md_name)
    title = plain_text(re.match(r'^#\s+(.+)$', markdown, re.MULTILINE).group(1).strip('# '))
    return Note(md_name, slug_of(md_name), title, markdown)


def owners(game, block):
    """The nearest file format blocks (those of the file list) whose structures include the block"""
    seen = {block.slug}
    frontier = [block.slug]
    while frontier:
        parents = []
        for slug in frontier:
            for parent in game.blocks[slug].referenced_by:
                if parent not in seen:
                    seen.add(parent)
                    parents.append(parent)
        found = [game.blocks[slug] for slug in parents if game.blocks[slug].files]
        if found:
            return found
        frontier = parents
    return []


def join_names(names, limit=4):
    return ', '.join(names[:limit]) + (', …' if len(names) > limit else '')


def format_phrase(label):
    """`main track file` -> `main track file format`, `image archive` -> `image archive file format`"""
    if not label:
        return 'file format'
    return label + (' format' if label.endswith(' file') else ' file format')


class Site:
    def __init__(self, base_url, google_site_verification=None):
        self.base_url = base_url.rstrip('/') + '/'
        self.google_site_verification = google_site_verification
        game_files = [m.group(1) for line in read_doc('README.md').split('\n') if (m := GAME_LIST_ITEM.match(line))]
        self.games = [parse_game(md_name) for md_name in game_files]
        other_files = sorted(
            f for f in os.listdir(DOCS_DIR) if f.endswith('.md') and f != 'README.md' and f not in game_files
        )
        self.notes = [parse_note(md_name) for md_name in other_files]
        self.games_by_md = {game.md_name: game for game in self.games}
        self.notes_by_md = {note.md_name: note for note in self.notes}
        self.games_by_block_name = {}
        for game in self.games:
            for block in game.blocks.values():
                self.games_by_block_name.setdefault(block.name, []).append(game)
        self.md = MarkdownIt('commonmark', {'html': True}).enable('table')
        self.md.add_render_rule('link_open', _render_link_open)
        self.md.add_render_rule('heading_open', _render_heading_open)
        self.md.add_render_rule('html_inline', _render_html_inline)
        self.pages = {}

    def updated(self):
        return max(game.updated for game in self.games)

    def build(self, out_dir):
        self.add_page(Page(self, ''), HOME_TITLE + ' – TailsLab', self.home_description(), self.home_body(), 'website')
        for game in self.games:
            self.add_game_pages(game)
        for note in self.notes:
            page = Page(self, f'{note.slug}/')
            description = shorten(plain_text(re.split(r'\n\s*\n', note.markdown.split('\n', 1)[1].strip())[0]), 160)
            crumbs = [(HOME_TITLE, ''), (note.title, None)]
            self.add_page(page, f'{note.title} – TailsLab', description, page.markdown(note.markdown), crumbs=crumbs)
        not_found = Page(self, '404.html', absolute=True)
        self.add_page(
            not_found,
            'Page not found – TailsLab',
            '',
            f'<h1>Page not found</h1><p><a href="{not_found.url("")}">{HOME_TITLE}</a></p>',
            sitemap=False,
        )
        self.write(out_dir)

    def add_page(self, page, title, description, body, og_type='article', crumbs=(), sitemap=True, lastmod=None):
        self.pages[page.path] = (page.html(title, description, body, og_type, crumbs), sitemap, lastmod)

    def home_description(self):
        return (
            'Byte-level specs of the Need for Speed game files, TNFS to NFS Most Wanted: FSH / QFS images, VIV '
            'archives, GEO, FCE, CRP car models, TRI, TRK, FRD tracks, BNK sound banks and more.'
        )

    def home_body(self):
        page = Page(self, '')
        sections = []
        for game in self.games:
            items = ''.join(
                f'<li><a href="{page.url(f"{game.slug}/{entry.block}/")}">{html.escape(join_names(entry.names))}</a>'
                + (f' <span class="summary">{html.escape(entry.label)}</span>' if entry.label else '')
                + '</li>'
                for entry in game.file_entries
            )
            sections.append(
                f'<section class="game" data-name="{html.escape(game.name.lower())}">'
                f'<h2><a href="{page.url(f"{game.slug}/")}">{html.escape(game.name)}</a></h2>'
                f'<ul class="entries">{items}</ul></section>'
            )
        notes = ''.join(
            f'<li><a href="{page.url(f"{note.slug}/")}">{html.escape(note.title)}</a></li>' for note in self.notes
        )
        return f"""<h1>{HOME_TITLE}</h1>
<p class="lead">Byte-level specs of the files of the Need for Speed games, from The Need for Speed (1994) to Need for
Speed: Most Wanted (2005): archives, images, 3D models, tracks, audio, fonts, car physics. They are generated by
<a href="{REPO_URL}">TailsLab</a> from the same Python definitions it parses, converts and writes the files with, so
they describe exactly what its parser reads.</p>
<input type="search" id="filter" placeholder="Filter by file name, e.g. FSH, FRD, GEOMETRY.BIN" aria-label="Filter formats">
{''.join(sections)}
<section class="game" data-name="ea compression colors"><h2>Shared by many games</h2><ul class="entries">{notes}</ul></section>
<script>
const filter = document.getElementById('filter');
filter.addEventListener('input', () => {{
  const query = filter.value.trim().toLowerCase();
  for (const game of document.querySelectorAll('.game')) {{
    const gameMatches = game.dataset.name.includes(query);
    let shown = 0;
    for (const item of game.querySelectorAll('li')) {{
      item.hidden = !(gameMatches || item.textContent.toLowerCase().includes(query));
      shown += !item.hidden;
    }}
    game.hidden = !shown;
  }}
}});
</script>"""

    def add_game_pages(self, game):
        page = Page(self, f'{game.slug}/', game)
        categories = {}
        for block in game.blocks.values():
            categories.setdefault(block.category, []).append(block)
        structures = ''.join(
            f'<h3>{html.escape(category)}</h3><ul class="entries">'
            + ''.join(
                f'<li><a href="{page.url(f"{game.slug}/{block.slug}/")}">{block.name}</a>'
                + (f' <span class="summary">{html.escape(s)}</span>' if (s := self.summary(block)) else '')
                + '</li>'
                for block in blocks
            )
            + '</ul>'
            for category, blocks in categories.items()
        )
        body = f"""<h1>{html.escape(game.name)} file formats</h1>
<p class="lead">Byte-level specs of the {html.escape(game.name)} files TailsLab reads and writes,
{len(game.blocks)} structures.</p>
<h2>Files</h2>
{page.markdown(game.files_markdown)}
<h2>Structures</h2>
{structures}"""
        description = shorten(
            f'{game.name} file formats: ' + ', '.join(name for entry in game.file_entries for name in entry.names), 160
        )
        crumbs = [(HOME_TITLE, ''), (game.name, None)]
        self.add_page(
            page, f'{game.name} file formats – TailsLab', description, body, crumbs=crumbs, lastmod=game.updated
        )
        for block in game.blocks.values():
            self.add_block_page(game, block)

    def summary(self, block):
        return first_sentence(plain_text(block.description)) if block.description else ''

    def add_block_page(self, game, block):
        page = Page(self, f'{game.slug}/{block.slug}/', game)
        block_owners = [] if block.files else owners(game, block)
        if block.files:
            heading = f'{join_names(block.file_names)} {format_phrase(block.file_label)}'
            subtitle = f'{html.escape(game.name)}, structure {block.name}'
            title = f'{join_names(block.file_names, 3)} {format_phrase(block.file_label)} – {game.name}'
        elif block_owners:
            names = list(dict.fromkeys(name for owner in block_owners for name in owner.file_names))
            heading = block.name
            subtitle = f'Structure of the {html.escape(join_names(names))} file format, {html.escape(game.name)}'
            title = f'{block.name} ({join_names(names, 2)} file format) – {game.name}'
        else:
            heading = block.name
            subtitle = f'Structure of the {html.escape(game.name)} files'
            title = f'{block.name} – {game.name} file format structure'
        description = plain_text(block.description)
        if description and description[-1] not in '.!?)':
            description += '.'
        if len(description) < 100 and block.field_names:
            description = (description + ' Fields: ' if description else f'{block.name} fields: ') + ', '.join(
                block.field_names
            )
        parts = [f'<h1>{html.escape(heading)}</h1>', f'<p class="subtitle">{subtitle}</p>']
        if block.files:
            parts.append('<div class="files">' + ''.join(page.markdown(e.markdown) for e in block.files) + '</div>')
        facts = f'<dt>Size</dt><dd>{html.escape(ESCAPED.sub(r"\1", block.size))} bytes</dd>'
        if block_owners:
            facts += '<dt>Part of</dt><dd>' + page.block_links(block_owners) + '</dd>'
        parts.append(f'<dl class="facts">{facts}</dl>')
        if block.description:
            parts.append(page.markdown(block.description))
        if block.table:
            parts.append('<h2>Fields</h2><div class="table-wrap">' + page.markdown(block.table) + '</div>')
        if block.referenced_by:
            used_by = [game.blocks[slug] for slug in block.referenced_by]
            parts.append('<h2>Used by</h2><p>' + page.block_links(used_by) + '</p>')
        other_games = [g for g in self.games_by_block_name[block.name] if g is not game]
        if other_games:
            links = ', '.join(
                f'<a href="{page.url(f"{g.slug}/{block.slug}/")}">{html.escape(g.name)}</a>' for g in other_games
            )
            parts.append(f'<h2>In other games</h2><p>{links}</p>')
        crumbs = [(HOME_TITLE, ''), (game.name, f'{game.slug}/'), (block.name, None)]
        self.add_page(
            page,
            f'{title} – TailsLab',
            shorten(description, 160),
            '\n'.join(parts),
            crumbs=crumbs,
            lastmod=game.updated,
        )

    def write(self, out_dir):
        if os.path.exists(out_dir):
            if os.listdir(out_dir) and not os.path.exists(os.path.join(out_dir, HASH_FILE)):
                raise ValueError(f'{out_dir} is not empty and not a site built by this script: not overwriting it')
            shutil.rmtree(out_dir)
        for path, (contents, _, _) in self.pages.items():
            target = os.path.join(out_dir, path + 'index.html' if path == '' or path.endswith('/') else path)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, 'w', encoding='utf-8', newline='\n') as f:
                f.write(contents)
        for name, source in ASSETS.items():
            shutil.copyfile(source, os.path.join(out_dir, name))
        urls = []
        for path, (_, in_sitemap, lastmod) in self.pages.items():
            if in_sitemap:
                lastmod = lastmod or (self.updated() if path == '' else None)
                lastmod_tag = f'<lastmod>{lastmod}</lastmod>' if lastmod else ''
                urls.append(f'<url><loc>{html.escape(self.base_url + path)}</loc>{lastmod_tag}</url>\n')
        with open(os.path.join(out_dir, 'sitemap.xml'), 'w', encoding='utf-8', newline='\n') as f:
            f.write(
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{"".join(urls)}</urlset>\n'
            )
        digest = hashlib.sha256()
        for root, dirs, files in os.walk(out_dir):
            dirs.sort()
            for name in sorted(files):
                path = os.path.join(root, name)
                digest.update(os.path.relpath(path, out_dir).replace(os.sep, '/').encode() + b'\0')
                with open(path, 'rb') as f:
                    digest.update(f.read() + b'\0')
        with open(os.path.join(out_dir, HASH_FILE), 'w', encoding='utf-8', newline='\n') as f:
            f.write(digest.hexdigest() + '\n')
        print(f'Wrote {len(self.pages)} pages to {out_dir}, hash {digest.hexdigest()}')


class Page:
    def __init__(self, site, path, game=None, absolute=False):
        self.site = site
        self.path = path
        self.game = game
        self.absolute = absolute

    def url(self, target):
        """Link to the site path `target` (`nfs3/frdmap/`, `style.css`, `` = home) from this page"""
        if self.absolute:
            return self.site.base_url + target
        return '../' * self.path.count('/') + target or './'

    def resolve(self, href):
        """A link of the Markdown specs as a link of the site"""
        if re.match(r'^[a-zA-Z][a-zA-Z0-9+.-]*:', href) or href.startswith('//'):
            return href
        path, _, anchor = href.partition('#')
        hash_part = f'#{anchor}' if anchor else ''
        if not path:
            if self.game:
                for game in [self.game] + self.site.games:
                    if anchor.lower() in game.blocks:
                        return self.url(f'{game.slug}/{anchor.lower()}/')
            return href
        target = posixpath.normpath(posixpath.join(DOCS_DIR, path))
        md_name = target.removeprefix(DOCS_DIR + '/')
        if md_name == 'README.md':
            return self.url('')
        if game := self.site.games_by_md.get(md_name):
            if anchor in game.blocks:
                return self.url(f'{game.slug}/{anchor}/')
            return self.url(f'{game.slug}/') + hash_part
        if note := self.site.notes_by_md.get(md_name):
            return self.url(f'{note.slug}/') + hash_part
        kind = 'blob' if posixpath.splitext(target)[1] else 'tree'
        return f'{REPO_URL}/{kind}/main/{target}{hash_part}'

    def markdown(self, text):
        return self.site.md.render(text, {'page': self})

    def block_links(self, blocks):
        return ', '.join(f'<a href="{self.url(f"{self.game.slug}/{b.slug}/")}">{b.name}</a>' for b in blocks)

    def html(self, title, description, body, og_type, crumbs):
        site = self.site
        canonical = site.base_url + ('' if self.path == '404.html' else self.path)
        head = [
            f'<title>{html.escape(title)}</title>',
            f'<meta name="description" content="{html.escape(description)}">' if description else '',
            f'<link rel="canonical" href="{html.escape(canonical)}">',
            f'<meta property="og:type" content="{og_type}">',
            '<meta property="og:site_name" content="TailsLab">',
            f'<meta property="og:title" content="{html.escape(title)}">',
            f'<meta property="og:description" content="{html.escape(description)}">' if description else '',
            f'<meta property="og:url" content="{html.escape(canonical)}">',
            f'<meta property="og:image" content="{site.base_url}tailslab-256.png">',
            f'<link rel="icon" href="{self.url("favicon.ico")}" sizes="any">',
            f'<link rel="apple-touch-icon" href="{self.url("tailslab-256.png")}">',
            f'<link rel="stylesheet" href="{self.url("style.css")}">',
        ]
        if self.path == '' and site.google_site_verification:
            head.append(
                f'<meta name="google-site-verification" content="{html.escape(site.google_site_verification)}">'
            )
        breadcrumbs = ''
        if crumbs:
            items = [
                {'@type': 'ListItem', 'position': i + 1, 'name': name}
                | ({'item': site.base_url + target} if target is not None else {})
                for i, (name, target) in enumerate(crumbs)
            ]
            ld = json.dumps({'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': items})
            head.append(f'<script type="application/ld+json">{ld.replace("</", "<\\/")}</script>')
            breadcrumbs = (
                '<nav class="breadcrumbs" aria-label="Breadcrumb">'
                + ' › '.join(
                    f'<a href="{self.url(target)}">{html.escape(name)}</a>' if target is not None else html.escape(name)
                    for name, target in crumbs
                )
                + '</nav>'
            )
        head_html = '\n'.join(line for line in head if line)
        return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
{head_html}
</head>
<body>
<header class="site-header"><div class="wrap">
<a class="brand" href="{self.url('')}"><img src="{self.url('tailslab-256.png')}" alt="" width="28" height="28">TailsLab</a>
<span class="tagline">Need for Speed file formats</span>
<nav><a href="{KOFI_URL}">☕ Support on Ko-fi</a><a href="{REPO_URL}">GitHub</a></nav>
</div></header>
<main class="wrap">
{breadcrumbs}
{body}
</main>
<footer class="site-footer"><div class="wrap">
Generated by <a href="{REPO_URL}">TailsLab</a> from the code it reads and writes the files with.
Something missing or wrong? <a href="{REPO_URL}/issues/new">Open an issue</a>.
</div></footer>
</body>
</html>
"""


def _render_link_open(self, tokens, idx, options, env):
    token = tokens[idx]
    token.attrSet('href', env['page'].resolve(token.attrGet('href')))
    return self.renderToken(tokens, idx, options, env)


def _render_heading_open(self, tokens, idx, options, env):
    tokens[idx].attrSet('id', github_slug(tokens[idx + 1].content))
    return self.renderToken(tokens, idx, options, env)


def _render_html_inline(self, tokens, idx, options, env):
    content = tokens[idx].content
    return content if ALLOWED_INLINE_HTML.fullmatch(content) else html.escape(content)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Build the format docs website from resources/*.md')
    parser.add_argument('--out', default='site', help='output folder (default: site)')
    parser.add_argument('--base-url', default=SITE_URL, help=f'the URL the site is published at (default: {SITE_URL})')
    parser.add_argument('--google-site-verification', default='', help='the Google Search Console verification token')
    args = parser.parse_args()
    Site(args.base_url, args.google_site_verification or None).build(args.out)
