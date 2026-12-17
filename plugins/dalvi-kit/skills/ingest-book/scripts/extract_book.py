"""Extract a book into one Markdown file per section, plus a JSON manifest.

Formats: EPUB, DOCX, HTML/XHTML, Markdown and plain text with the standard
library. PDF uses PyMuPDF when installed (best: outline, printed page labels,
image detection), then pypdf, then poppler's `pdftotext` program. MOBI, AZW and
AZW3 go through calibre's `ebook-convert` when it is installed. Files with DRM
or a password are refused, never worked around.

Usage:
  python3 -I extract_book.py info <book>                 metadata and sections as JSON; writes nothing
  python3 -I extract_book.py extract <book> --out <dir>  writes <dir>/manifest.json and <dir>/sections/NN-<slug>.md
  python3 -I extract_book.py render <book.pdf> --pages 16,64 --out <dir>   PNG of PDF pages (needs PyMuPDF),
                              to read a figure or box that extracted garbled
  options: --pdf-engine auto|pymupdf|pypdf|pdftotext     --chunk-pages N (PDF without outline, default 20)
           --toc <file.json>  PDF only: [{"title": "1 Introduction", "page": 10}, ...] with 1-based PDF
                              pages, taken from the printed contents; replaces the PDF's own outline
           --columns auto|1|2 PDF only: reading order of two-column pages (auto: detected page by page)
           --page-offset N    PDF only: printed page = PDF page - N in the "[p. N]" markers (info
                              reports the offset it finds in the running headers as page_offset)

Each section file starts with "# <title>". Where the source has page numbers
(PDF pages, EPUB page-break markers), the text carries markers like "[p. 45]",
using the printed page label when the PDF defines one that reads as text.

Two-column PDFs (a scan with an OCR layer, or born digital): a plain
top-to-bottom sort stitches the left and right columns together line by line.
With PyMuPDF, `info` reports `columns: 2` and the pages are read column by
column, band by band, with running headers dropped and line-end hyphens
joined; with pdftotext, two-column pages use its reading-order mode.

Run it with -I: the book is outside data. -I also hides the user's own
site-packages (pip install --user), so for the optional PDF libraries only the
script appends that folder at the end of sys.path, after the standard library.

Exit codes: 0 ok · 2 unsupported or unreadable input · 3 DRM or password · 4 no text layer (scan).
"""
import argparse
import hashlib
import html
import importlib
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from html.parser import HTMLParser
from urllib.parse import unquote


class BookError(Exception):
    def __init__(self, message, code=2):
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------- helpers

def import_optional(name):
    try:
        return importlib.import_module(name)
    except ImportError:
        pass
    if not sys.flags.no_user_site:
        return None
    import site
    user_site = site.getusersitepackages()
    if os.path.isdir(user_site) and user_site not in sys.path:
        sys.path.append(user_site)
    try:
        return importlib.import_module(name)
    except ImportError:
        return None


def parse_xml(data):
    """Parse XML from inside the book. ElementTree never fetches external
    entities, and expat >= 2.4.1 caps entity expansion; refusing any entity
    declaration closes the rest (billion laughs on an old expat)."""
    if re.search(rb"<!ENTITY", data[:65536] if isinstance(data, bytes) else data.encode()[:65536]):
        raise BookError("XML with entity declarations refused (possible entity-expansion attack)")
    try:
        return ET.fromstring(data)
    except ET.ParseError as e:
        raise BookError(f"malformed XML inside the book: {e}")


MAX_MEMBER = 200 * 1024 * 1024


def zip_read(z, name):
    """Read one member of an EPUB/DOCX, refusing a zip bomb."""
    info = z.getinfo(name)
    if info.file_size > MAX_MEMBER:
        raise BookError(f"{name} inside the archive is over {MAX_MEMBER >> 20} MB uncompressed: refused")
    return z.read(name)


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def slugify(text, maxlen=60):
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return (text[:maxlen].rstrip("-")) or "section"


def clean_text(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("­", "")
    text = re.sub(r"[ \t ]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def isbn_valid(d):
    if len(d) == 13 and d.isdigit():
        s = sum((1 if i % 2 == 0 else 3) * int(c) for i, c in enumerate(d[:12]))
        return (10 - s % 10) % 10 == int(d[12])
    if len(d) == 10 and d[:9].isdigit() and (d[9].isdigit() or d[9] == "X"):
        s = sum((10 - i) * int(c) for i, c in enumerate(d[:9]))
        s += 10 if d[9] == "X" else int(d[9])
        return s % 11 == 0
    return False


def isbn13(d):
    if len(d) == 13:
        return d
    core = "978" + d[:9]
    s = sum((1 if i % 2 == 0 else 3) * int(c) for i, c in enumerate(core))
    return core + str((10 - s % 10) % 10)


def find_isbn(text):
    for m in re.finditer(r"ISBN(?:-1[03])?\s*:?\s*([0-9][0-9\-\s]{8,20}[0-9Xx]?)", text or "", re.I):
        digits = re.sub(r"[\s-]", "", m.group(1)).upper()
        for n in (13, 10):
            if isbn_valid(digits[:n]):
                return isbn13(digits[:n])
    for m in re.finditer(r"\b97[89](?:[\-\s]?\d){10}\b", text or ""):
        digits = re.sub(r"[\s-]", "", m.group(0))
        if isbn_valid(digits):
            return digits
    return None


FRONT = re.compile(r"(?i)^(front matter|cover|capa|title page|folha de rosto|copyright|direitos|dedica|"
                   r"table of contents|contents|sum[aá]rio|[ií]ndice$|epigraph|ep[ií]grafe|half.?title)")
BACK = re.compile(r"(?i)^(index|[ií]ndice remissivo|about the authors?|sobre o autor|sobre os autores|"
                  r"colophon|colof[aã]o|also by|outros livros|notes$|notas$)")


def section_kind(title):
    t = (title or "").strip()
    if FRONT.search(t):
        return "front"
    if BACK.search(t):
        return "back"
    return "body"


JUNK_TITLE = re.compile(r"(?i)\.(indd|docx?|pdf|qxd|pages|odt|rtf|tex|p65|html?)$|^(untitled|sem t[ií]tulo)$|^microsoft (word|powerpoint) - ")


def clean_title(title):
    title = re.sub(r"\s+", " ", title or "").strip()
    return None if not title or JUNK_TITLE.search(title) else title


PAGE_MARK = re.compile(r"\[p\. ([^\]]+)\]")


def page_span(text):
    marks = PAGE_MARK.findall(text)
    if not marks:
        return None
    return marks[0] if marks[0] == marks[-1] else f"{marks[0]}-{marks[-1]}"


GARBLE = re.compile(r"(?:/\d{1,3}){2,}|\(cid:\d+\)|\bi\d{3}\b")


def looks_garbled(text):
    words = len(re.findall(r"\w+", text))
    return words > 50 and len(GARBLE.findall(text)) / words > 0.05


# ------------------------------------------------------- HTML -> Markdown

class HTMLToMarkdown(HTMLParser):
    """Good-enough XHTML to Markdown for reading: headings, paragraphs, lists,
    quotes, code, tables as pipe rows, figures as alt text, page breaks."""

    SKIP = {"script", "style", "head", "svg", "math"}
    BLOCK = {"p", "div", "section", "article", "header", "footer", "aside", "figure",
             "figcaption", "table", "dl", "dt", "dd", "nav", "main", "body", "caption"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.skip_stack = []
        self.lists = []
        self.pre = 0
        self.heading = None
        self.heading_buf = []
        self.first_heading = None

    def _emit(self, s):
        self.out.append(s)

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if self.skip_stack:
            if tag == self.skip_stack[-1]:
                self.skip_stack.append(tag)
            return
        if tag in self.SKIP:
            self.skip_stack.append(tag)
            return
        kind = (a.get("epub:type", "") + " " + a.get("role", "")).lower()
        if "pagebreak" in kind:
            label = a.get("title") or a.get("aria-label") or ""
            if not label:
                m = re.search(r"(\d+|[ivxlcdm]+)$", a.get("id", ""), re.I)
                label = m.group(1) if m else ""
            if label:
                self._emit(f"\n\n[p. {label.strip()}]\n\n")
            self.skip_stack.append(tag)  # the marker's own text is just the number
            return
        if re.fullmatch(r"h[1-6]", tag):
            self._emit("\n\n" + "#" * int(tag[1]) + " ")
            self.heading, self.heading_buf = tag, []
        elif tag in self.BLOCK:
            self._emit("\n\n")
        elif tag == "blockquote":
            self._emit("\n\n> ")
        elif tag == "br":
            self._emit("\n")
        elif tag in ("ul", "ol"):
            self.lists.append([tag, 0])
            self._emit("\n")
        elif tag == "li":
            depth = max(len(self.lists) - 1, 0)
            if self.lists and self.lists[-1][0] == "ol":
                self.lists[-1][1] += 1
                marker = f"{self.lists[-1][1]}."
            else:
                marker = "-"
            self._emit("\n" + "  " * depth + marker + " ")
        elif tag == "pre":
            self.pre += 1
            self._emit("\n\n```\n")
        elif tag == "code" and not self.pre:
            self._emit("`")
        elif tag == "tr":
            self._emit("\n|")
        elif tag in ("td", "th"):
            self._emit(" ")
        elif tag == "hr":
            self._emit("\n\n---\n\n")
        elif tag == "img":
            alt = a.get("alt", "").strip()
            if alt:
                self._emit(f" [figure: {alt}] ")
        elif tag == "sup":
            self._emit("^")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in ("br", "hr", "img"):
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if self.skip_stack:
            if tag == self.skip_stack[-1]:
                self.skip_stack.pop()
            return
        if tag == self.heading:
            text = re.sub(r"\s+", " ", "".join(self.heading_buf)).strip()
            if text and self.first_heading is None:
                self.first_heading = text
            self.heading = None
            self._emit("\n\n")
        elif tag in self.BLOCK or tag == "blockquote":
            self._emit("\n\n")
        elif tag in ("ul", "ol"):
            if self.lists:
                self.lists.pop()
            self._emit("\n")
        elif tag == "pre":
            self.pre = max(self.pre - 1, 0)
            self._emit("\n```\n\n")
        elif tag == "code" and not self.pre:
            self._emit("`")
        elif tag in ("td", "th"):
            self._emit(" |")

    def handle_data(self, data):
        if self.skip_stack:
            return
        if self.pre:
            self._emit(data)
        else:
            self._emit(re.sub(r"\s+", " ", data))
        if self.heading:
            self.heading_buf.append(data)

    def markdown(self):
        text = "".join(self.out)
        text = re.sub(r"[ \t]+\n", "\n", text)
        text = re.sub(r"\n[ \t]+(?=[^\s\-\d])", "\n", text)
        return clean_text(text)


def html_to_markdown(markup):
    parser = HTMLToMarkdown()
    parser.feed(markup)
    parser.close()
    return parser.markdown(), parser.first_heading


def split_markdown(md, fallback_title):
    """Split Markdown at the shallowest heading level that yields 3+ sections."""
    for level in (1, 2, 3):
        pattern = re.compile(rf"^{'#' * level} (?!#)(.+)$", re.M)
        hits = list(pattern.finditer(md))
        if len(hits) >= 3:
            sections = []
            if md[:hits[0].start()].strip():
                sections.append({"title": "Front matter", "text": md[:hits[0].start()].strip()})
            for i, h in enumerate(hits):
                end = hits[i + 1].start() if i + 1 < len(hits) else len(md)
                sections.append({"title": h.group(1).strip(), "text": md[h.end():end].strip()})
            return sections
    return chunk_text(md, fallback_title)


def chunk_text(text, title, size=40000):
    if len(text) <= size:
        return [{"title": title, "text": text}]
    parts, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            cut = text.rfind("\n\n", start + size // 2, end)
            end = cut if cut > 0 else end
        parts.append({"title": f"{title} (part {len(parts) + 1})", "text": text[start:end].strip()})
        start = end
    return parts


# ------------------------------------------------------------------- EPUB

NS = {
    "c": "urn:oasis:names:tc:opendocument:xmlns:container",
    "opf": "http://www.idpf.org/2007/opf",
    "dc": "http://purl.org/dc/elements/1.1/",
    "ncx": "http://www.daisy.org/z3986/2005/ncx/",
    "enc": "http://www.w3.org/2001/04/xmlenc#",
}
FONT_OBFUSCATION = {"http://www.idpf.org/2008/embedding", "http://ns.adobe.com/pdf/enc#RC"}


class NavParser(HTMLParser):
    """Collect (href, label) from the <nav epub:type="toc"> of an EPUB 3 nav document."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth_in_toc = 0
        self.href = None
        self.buf = []
        self.entries = []

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag == "nav":
            if self.depth_in_toc or "toc" in a.get("epub:type", "").split():
                self.depth_in_toc += 1
        elif tag == "a" and self.depth_in_toc:
            self.href, self.buf = a.get("href", ""), []

    def handle_endtag(self, tag):
        if tag == "nav" and self.depth_in_toc:
            self.depth_in_toc -= 1
        elif tag == "a" and self.href is not None:
            label = re.sub(r"\s+", " ", "".join(self.buf)).strip()
            if label:
                self.entries.append((self.href, label))
            self.href = None

    def handle_data(self, data):
        if self.href is not None:
            self.buf.append(data)


def zip_text(z, name):
    return zip_read(z, name).decode("utf-8", errors="replace")


def read_epub(path):
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        raise BookError("not a valid EPUB (not a zip file)")
    names = set(z.namelist())
    if "META-INF/rights.xml" in names:
        raise BookError("EPUB has DRM (META-INF/rights.xml): use a DRM-free copy", 3)
    if "META-INF/encryption.xml" in names:
        enc = parse_xml(zip_read(z, "META-INF/encryption.xml"))
        for data in enc.iter(f"{{{NS['enc']}}}EncryptedData"):
            method = data.find("enc:EncryptionMethod", NS)
            algorithm = method.get("Algorithm", "") if method is not None else ""
            ref = data.find(".//enc:CipherReference", NS)
            uri = ref.get("URI", "") if ref is not None else ""
            if algorithm not in FONT_OBFUSCATION and not re.search(r"\.(otf|ttf|woff2?)$", uri, re.I):
                raise BookError("EPUB content is encrypted (DRM): use a DRM-free copy", 3)

    container = parse_xml(zip_read(z, "META-INF/container.xml"))
    rootfile = container.find(".//c:rootfile", NS).get("full-path")
    opf = parse_xml(zip_read(z, rootfile))
    base = posixpath.dirname(rootfile)

    def resolve(href, rel_base=base):
        return posixpath.normpath(posixpath.join(rel_base, unquote(href.split("#")[0])))

    md = opf.find("opf:metadata", NS)
    def dc_all(tag):
        return [re.sub(r"\s+", " ", e.text).strip() for e in md.findall(f"dc:{tag}", NS) if e.text and e.text.strip()]
    isbn = None
    for ident in dc_all("identifier"):
        isbn = find_isbn("ISBN " + re.sub(r"(?i)^urn:isbn:", "", ident))
        if isbn:
            break
    dates = dc_all("date")
    year = re.search(r"\d{4}", dates[0]).group(0) if dates and re.search(r"\d{4}", dates[0]) else None
    meta = {
        "title": (dc_all("title") or [None])[0],
        "authors": dc_all("creator"),
        "language": (dc_all("language") or [None])[0],
        "publisher": (dc_all("publisher") or [None])[0],
        "year": year,
        "isbn": isbn,
    }

    manifest = {}
    for item in opf.find("opf:manifest", NS).findall("opf:item", NS):
        manifest[item.get("id")] = {
            "href": resolve(item.get("href")),
            "type": item.get("media-type", ""),
            "props": item.get("properties", ""),
        }
    spine_el = opf.find("opf:spine", NS)
    spine = [manifest[r.get("idref")] for r in spine_el.findall("opf:itemref", NS) if r.get("idref") in manifest]

    labels = {}
    nav = next((m for m in manifest.values() if "nav" in m["props"].split()), None)
    if nav and nav["href"] in names:
        parser = NavParser()
        parser.feed(zip_text(z, nav["href"]))
        for href, label in parser.entries:
            labels.setdefault(resolve(href, posixpath.dirname(nav["href"])), label)
    toc_id = spine_el.get("toc")
    if not labels and toc_id in manifest and manifest[toc_id]["href"] in names:
        ncx = parse_xml(zip_read(z, manifest[toc_id]["href"]))
        ncx_base = posixpath.dirname(manifest[toc_id]["href"])
        for point in ncx.iter(f"{{{NS['ncx']}}}navPoint"):
            text = point.find("ncx:navLabel/ncx:text", NS)
            content = point.find("ncx:content", NS)
            if text is not None and content is not None and text.text:
                labels.setdefault(resolve(content.get("src", ""), ncx_base), text.text.strip())

    sections = []
    for item in spine:
        if item["href"] not in names or "nav" in item["props"].split():
            continue
        if "html" not in item["type"] and not item["href"].endswith((".xhtml", ".html", ".htm")):
            continue
        text, first_heading = html_to_markdown(zip_text(z, item["href"]))
        if not text:
            continue
        label = labels.get(item["href"])
        if label is None and labels and sections:
            sections[-1]["text"] += "\n\n" + text  # continuation file of the previous chapter
            continue
        sections.append({"title": label or first_heading or f"Part {len(sections) + 1}", "text": text})
    if not sections:
        raise BookError("EPUB has no readable text in its spine")
    if not meta["isbn"]:
        meta["isbn"] = find_isbn("\n".join(s["text"] for s in sections[:4] + sections[-2:]))
    return meta, sections, "epub-stdlib"


# -------------------------------------------------------------------- PDF

def outline_sections(entries, page_count, page_texts, labels):
    """entries: [(level, title, first_page_index)] in reading order."""
    entries = [(lvl, t.strip(), p) for lvl, t, p in entries if 0 <= p < page_count and t and t.strip()]
    chosen = None
    for level in sorted({lvl for lvl, _, _ in entries}):
        at = [e for e in entries if e[0] == level]
        if len(at) < 3:
            continue
        # A PDF stitched from per-page files carries one bookmark per page,
        # named after the file ("1.pdf"): not chapters.
        junk = sum(1 for _, t, _ in at if JUNK_TITLE.search(t) or re.fullmatch(r"[\divxlc.\s]+", t, re.I))
        if junk > len(at) / 2 or (page_count >= 20 and len(at) > page_count * 0.6):
            continue
        chosen = at
        break
    if not chosen:
        return None
    chosen.sort(key=lambda e: e[2])
    sections = []

    def pages_text(a, b):
        return "\n\n".join(f"[p. {labels[i]}]\n{page_texts[i]}" for i in range(a, b + 1) if page_texts[i].strip())

    if chosen[0][2] > 0:
        front = pages_text(0, chosen[0][2] - 1)
        if len(front) > 500:
            sections.append({"title": "Front matter", "text": front})
    for i, (_, title, start) in enumerate(chosen):
        nxt = chosen[i + 1][2] if i + 1 < len(chosen) else page_count
        end = max(start, nxt - 1)
        sections.append({"title": title, "text": pages_text(start, end)})
    return sections


def chunk_pages(page_count, page_texts, labels, chunk):
    sections = []
    for a in range(0, page_count, chunk):
        b = min(a + chunk, page_count) - 1
        text = "\n\n".join(f"[p. {labels[i]}]\n{page_texts[i]}" for i in range(a, b + 1) if page_texts[i].strip())
        sections.append({"title": f"Pages {labels[a]}-{labels[b]}", "text": text})
    return sections


def text_layer(page_texts, image_pages=None):
    empty = [i for i, t in enumerate(page_texts) if len(t.strip()) < 30]
    if not page_texts:
        return "none", 0
    ratio = len(empty) / len(page_texts)
    if ratio >= 0.8 and (image_pages is None or len(set(empty) & image_pages) >= 0.8 * len(empty)):
        return "none", len(empty)
    return ("partial" if ratio > 0.1 else "ok"), len(empty)


def quiet_mupdf(pymupdf):
    """MuPDF prints its own errors ("MuPDF error: format error: ...", e.g. a
    broken color profile) to stdout, which corrupts the JSON of `info`. Keep
    them off the screen; they are counted in the manifest instead."""
    tools = getattr(pymupdf, "TOOLS", None)
    if tools is not None:
        for name in ("mupdf_display_errors", "mupdf_display_warnings"):
            if hasattr(tools, name):
                getattr(tools, name)(False)
    if hasattr(pymupdf, "set_messages"):
        try:
            pymupdf.set_messages(fd=2)
        except Exception:
            pass


# Page layout. An item is (x0, y0, x1, y1, text): a line, or a piece of one,
# in page units (points with PyMuPDF; character columns and rows with
# `pdftotext -layout`).

def median(values):
    values = sorted(values)
    return values[len(values) // 2] if values else 0


def overlaps(a, b, share=0.3):
    """Side by side: the vertical ranges of a and b overlap by more than `share` of the shorter one."""
    return min(a[3], b[3]) - max(a[1], b[1]) > share * min(a[3] - a[1], b[3] - b[1])


def find_gutter(items, width):
    """x of the blank gutter between two text columns, or None for one column.
    Needs prose on both sides (lines filling most of their column), side by
    side, and few lines across the gap: a two-column table or an index of
    short entries is not taken for columns."""
    items = [it for it in items if it[4].strip()]
    if len(items) < 10:
        return None
    xmin, xmax = min(it[0] for it in items), max(it[2] for it in items)
    span = xmax - xmin
    if span < 0.3 * width:
        return None
    cover = [0] * 100
    for x0, _, x1, _, _ in items:
        for k in range(max(int((x0 - xmin) / span * 100), 0), min(int((x1 - xmin) / span * 100), 99) + 1):
            cover[k] += 1
    k = min(range(35, 66), key=lambda k: (cover[k], abs(k - 50)))
    gutter, tol = xmin + (k + 0.5) * span / 100, 0.01 * width
    left = [it for it in items if it[2] <= gutter + tol]
    right = [it for it in items if it[2] > gutter + tol and it[0] >= gutter - tol]
    if len(left) < 5 or len(right) < 5 or len(items) - len(left) - len(right) > 0.15 * len(items):
        return None
    if (median([it[2] - it[0] for it in left]) < 0.6 * (gutter - xmin)
            or median([it[2] - it[0] for it in right]) < 0.6 * (xmax - gutter)):
        return None
    beside = sum(1 for r in right if any(overlaps(r, l) for l in left))
    return gutter if beside >= max(3, 0.4 * min(len(left), len(right))) else None


def rows(items):
    """Text lines from items, top to bottom; items on the same row joined left to right."""
    out, row = [], []
    for it in sorted(items, key=lambda it: (it[1] + it[3]) / 2):
        if row:
            first = row[0]
            if (it[1] + it[3] - first[1] - first[3]) / 2 > 0.5 * min(it[3] - it[1], first[3] - first[1]):
                out.append(" ".join(t[4] for t in sorted(row)))
                row = []
        row.append(it)
    if row:
        out.append(" ".join(t[4] for t in sorted(row)))
    return out


def order_columns(items, gutter, tol):
    """Reading order of a two-column page: the left column, then the right,
    band by band. A line across the gutter with nothing beside it (a title, a
    wide figure or table) closes one band and opens the next."""
    side = ["L" if it[2] <= gutter + tol else "R" if it[0] >= gutter - tol else "S" for it in items]
    cols = [it for it, s in zip(items, side) if s != "S"]
    for n, it in enumerate(items):
        if side[n] == "S" and any(overlaps(it, c) for c in cols):
            side[n] = "L" if (it[0] + it[2]) / 2 < gutter else "R"
    bands = []
    for n in sorted(range(len(items)), key=lambda n: (items[n][1] + items[n][3]) / 2):
        kind = "full" if side[n] == "S" else "cols"
        if not bands or bands[-1][0] != kind:
            bands.append((kind, [], []))
        bands[-1][2 if side[n] == "R" else 1].append(items[n])
    return [line for _, first, second in bands for line in rows(first) + rows(second)]


def top_group(items, gap, limit):
    """Indexes of the one or two rows at the top of the page that a blank gap
    sets apart from the rest: a running header. Empty if there is none."""
    group, bottom = [], None
    for n in sorted(range(len(items)), key=lambda n: items[n][1]):
        if group and items[n][1] - bottom >= gap:
            break
        group.append(n)
        bottom = items[n][3] if bottom is None else max(bottom, items[n][3])
    else:
        return []
    if (bottom > limit or len(items) - len(group) < 3 or len(rows([items[n] for n in group])) > 2
            or any(len(items[n][4]) > 100 for n in group)):
        return []
    return group


def split_furniture(items, height):
    """(header, body, footer): running header and footer candidates in the top
    and bottom 12% of the page, apart from the body; the rest is body."""
    if len(items) < 6:
        return [], items, []
    gap = 0.6 * median([it[3] - it[1] for it in items])
    head = set(top_group(items, gap, 0.12 * height))
    mirrored = [(x0, height - y1, x1, height - y0, t) for x0, y0, x1, y1, t in items]
    foot = set(top_group(mirrored, gap, 0.12 * height)) - head
    return ([items[n] for n in sorted(head)],
            [it for n, it in enumerate(items) if n not in head and n not in foot],
            [items[n] for n in sorted(foot)])


OCR_DIGITS = str.maketrans("lI|Oo", "11100")
OCR_CONFUSED = {("1", "2"), ("1", "7")}  # (read, printed): OCR often reads a 2 or a 7 as 1


def folios(text):
    """Page numbers at the start or end of a header or footer line, with OCR look-alikes (l, O) as digits."""
    tokens = text.split()
    found = []
    for tok in {tokens[0], tokens[-1]} if tokens else ():
        tok = tok.strip(".,;:-–—()[]")
        if re.fullmatch(r"[0-9lI|Oo]{1,4}", tok) and re.search(r"\d", tok):
            found.append(tok.translate(OCR_DIGITS))
    return found


def folio_agrees(folio, expected):
    want = str(expected)
    return expected > 0 and len(folio) == len(want) and all(
        a == b or (a, b) in OCR_CONFUSED for a, b in zip(folio, want))


def furniture_key(text):
    """A header line without its numbers, to spot the same running header on many pages."""
    return " ".join(re.findall(r"[^\W\d_]{2,}", text.lower()))


def dehyphenate(text):
    """Join a word broken at a line end ("produ-" + "ção") when the rest starts
    in lowercase; a compound broken at its hyphen and repeated on the next line
    ("produtor-" + "-consumidor") keeps one hyphen."""
    text = re.sub(r"([^\W\d_])-\n-(?=[^\W\d_])", r"\1-", text)
    return re.sub(r"([^\W\d_])-\n([^\W\d_]+)",
                  lambda m: m.group(1) + m.group(2) if m.group(2)[0].islower() else m.group(0), text)


def detect_offset(page_folios):
    """page_folios: {page index: [folios]}. The most common PDF page minus
    printed page, how many pages agree with it, and how many have a folio."""
    counts = {}
    for i, found in page_folios.items():
        for d in {i + 1 - int(f) for f in found}:
            counts[d] = counts.get(d, 0) + 1
    if not counts:
        return None, 0, 0
    best = max(counts, key=lambda d: (counts[d], -abs(d)))
    agree = sum(1 for i, found in page_folios.items() if any(folio_agrees(f, i + 1 - best) for f in found))
    if len(page_folios) < 3 or agree < 0.6 * len(page_folios):
        return None, agree, len(page_folios)
    return best, agree, len(page_folios)


def mupdf_items(page_dict):
    """The lines of a PyMuPDF "dict" as items. A line is cut where its spans
    jump across a wide gap, in case the OCR layer runs one row over both columns."""
    items = []

    def close(piece):
        text = re.sub(r"\s+", " ", piece[4]).strip()
        if text:
            items.append((piece[0], piece[1], piece[2], piece[3], text))

    for block in page_dict.get("blocks", []):
        if block.get("type", 0) != 0:
            continue
        for line in block.get("lines", []):
            piece = None
            for span in line.get("spans", []):
                text = span.get("text", "")
                if not text.strip():
                    if piece:
                        piece[4] += " "
                    continue
                x0, y0, x1, y1 = span["bbox"]
                size = max(span.get("size", 0), 1)
                if piece and x0 - piece[2] > 2 * size:
                    close(piece)
                    piece = None
                if piece is None:
                    piece = [x0, y0, x1, y1, text]
                    continue
                if x0 - piece[2] > 0.15 * size and not piece[4].endswith(" ") and not text.startswith(" "):
                    piece[4] += " "
                piece = [min(piece[0], x0), min(piece[1], y0), max(piece[2], x1), max(piece[3], y1), piece[4] + text]
            if piece:
                close(piece)
    return items


def compose_pages(pages, columns):
    """Text of each page, and the layout report. A page is rebuilt from its
    items when it has two columns (or the book does, or --columns 2): column
    order, running headers dropped, line-end hyphens joined. Any other page
    keeps PyMuPDF's top-to-bottom text."""
    two = [n for n, p in enumerate(pages) if p["gutter"] is not None]
    book_two = len(two) >= max(1, 0.3 * sum(1 for p in pages if len(p["body"]) >= 10))
    book_gutter = median([p["gutter"] / p["width"] for p in pages if p["gutter"] is not None]) or 0.5
    edges = [(n, it) for n, p in enumerate(pages) for it in p["head"] + p["foot"]]
    seen, page_folios = {}, {}
    for n, it in edges:
        seen.setdefault(furniture_key(it[4]), set()).add(n)
        page_folios.setdefault(n, []).extend(folios(it[4]))
    repeated = {k for k, s in seen.items() if k and len(s) >= 3}
    offset, agree, total = detect_offset({n: f for n, f in page_folios.items() if f})

    def keep(n, it):
        key = furniture_key(it[4])
        return bool(key) and key not in repeated and not (
            offset is not None and any(folio_agrees(f, n + 1 - offset) for f in folios(it[4])))

    texts = []
    for n, p in enumerate(pages):
        rebuild = columns == "2" or (columns == "auto" and (p["gutter"] is not None or book_two))
        if not rebuild or not (p["head"] or p["body"] or p["foot"]):
            texts.append(p["plain"])
            continue
        gutter = p["gutter"] if p["gutter"] is not None else book_gutter * p["width"]
        lines = (rows([it for it in p["head"] if keep(n, it)])
                 + order_columns(p["body"], gutter, 0.01 * p["width"])
                 + rows([it for it in p["foot"] if keep(n, it)]))
        texts.append(clean_text(dehyphenate("\n".join(lines))))
    return texts, {"columns": 2 if book_two else 1, "two_column_pages": len(two), "page_offset": offset,
                   "page_offset_support": f"{agree}/{total}" if offset is not None else None}


HEX_STRING = re.compile(r"<[0-9A-Fa-f]{2,}>")


def page_labels(raw):
    """The label of each page for the "[p. N]" markers, and whether they come
    from the PDF. PyMuPDF returns a prefix that is not plain ASCII as the PDF's
    hex string ("<FEFF00430031007E>10" for "C1~10"). One such label discards
    them all: the prefix may be an InDesign section name that is not printed, or
    part of the printed number ("1-10"), and only the running headers can tell."""
    if not any(raw) or any(HEX_STRING.search(label) for label in raw):
        return [str(i + 1) for i in range(len(raw))], False
    return [label or str(i + 1) for i, label in enumerate(raw)], True


def read_pdf_pymupdf(path, pymupdf, columns):
    quiet_mupdf(pymupdf)
    try:
        doc = pymupdf.open(path)
    except Exception as e:
        raise BookError(f"PyMuPDF cannot open the PDF: {e}")
    if doc.needs_pass:
        raise BookError("PDF is password-protected", 3)
    flags = getattr(pymupdf, "TEXTFLAGS_TEXT", None)
    pages, raw_labels, image_pages = [], [], set()
    for i, page in enumerate(doc):
        tp = page.get_textpage(flags=flags) if flags is not None else page.get_textpage()
        plain = clean_text(page.get_text(sort=True, textpage=tp))
        head, body, foot = split_furniture(mupdf_items(page.get_text("dict", textpage=tp)), page.rect.height)
        pages.append({"plain": plain, "head": head, "body": body, "foot": foot, "width": page.rect.width,
                      "gutter": find_gutter(body, page.rect.width)})
        try:
            raw_labels.append(page.get_label() or "")
        except Exception:
            raw_labels.append("")
        if len(plain) < 30 and page.get_images(full=True):
            image_pages.add(i)
    texts, layout = compose_pages(pages, columns)
    labels, layout["has_labels"] = page_labels(raw_labels)
    info = doc.metadata or {}
    toc = [(lvl, title, page - 1) for lvl, title, page in doc.get_toc(simple=True)]
    return info, texts, labels, toc, image_pages, "pymupdf", layout


def read_pdf_pypdf(path, pypdf):
    try:
        reader = pypdf.PdfReader(path)
    except Exception as e:
        raise BookError(f"pypdf cannot open the PDF: {e}")
    if reader.is_encrypted:
        try:
            ok = reader.decrypt("")
        except Exception:
            ok = 0
        if not ok:
            raise BookError("PDF is password-protected", 3)
    texts = [clean_text(p.extract_text() or "") for p in reader.pages]
    try:
        labels = list(reader.page_labels) or [str(i + 1) for i in range(len(texts))]
        has_labels = "/PageLabels" in reader.trailer["/Root"]
    except Exception:
        labels, has_labels = [str(i + 1) for i in range(len(texts))], False
    toc = []

    def walk(items, level):
        for it in items:
            if isinstance(it, list):
                walk(it, level + 1)
            else:
                try:
                    toc.append((level, it.title, reader.get_destination_page_number(it)))
                except Exception:
                    pass
    try:
        walk(reader.outline, 1)
    except Exception:
        pass
    raw = reader.metadata or {}
    info = {"title": raw.get("/Title"), "author": raw.get("/Author")}
    # pypdf gives no line positions here: columns are not checked.
    layout = {"columns": None, "two_column_pages": None, "page_offset": None, "page_offset_support": None,
              "has_labels": has_labels}
    return info, texts, labels, toc, None, "pypdf", layout


def layout_items(page_text):
    """Pieces of a `pdftotext -layout` page, split at runs of 3+ spaces, as items in characters and rows."""
    return [(m.start(), r, m.end(), r + 1, m.group(0))
            for r, line in enumerate(page_text.split("\n"))
            for m in re.finditer(r"\S+(?: {1,2}\S+)*", line)]


def read_pdf_pdftotext(path, columns):
    exe = shutil.which("pdftotext")
    if not exe:
        raise BookError("no PDF extractor: install PyMuPDF (pip install pymupdf), pypdf, or poppler's pdftotext")

    def run(*mode):
        res = subprocess.run([exe, *mode, "-enc", "UTF-8", path, "-"], capture_output=True)
        if res.returncode != 0:
            err = res.stderr.decode("utf-8", "replace")
            code = 3 if re.search(r"(?i)password|encrypt", err) else 2
            raise BookError(f"pdftotext failed: {err.strip()}", code)
        pages = res.stdout.decode("utf-8", "replace").split("\f")
        if pages and not pages[-1].strip():
            pages.pop()
        return pages

    pages = run("-layout")
    items = [layout_items(p) for p in pages]
    two = [n for n, p in enumerate(pages)
           if find_gutter(items[n], max((len(line) for line in p.split("\n")), default=0)) is not None]
    # -layout keeps the columns side by side on each line; on those pages use
    # pdftotext's own reading order instead.
    pick = range(len(pages)) if columns == "2" else [] if columns == "1" else two
    if pick:
        flowing = run()
        if len(flowing) == len(pages):
            for n in pick:
                pages[n] = flowing[n]
    texts = [clean_text(p) for p in pages]
    labels = [str(i + 1) for i in range(len(texts))]
    layout = {"columns": 2 if len(two) >= max(1, 0.3 * sum(1 for it in items if len(it) >= 10)) else 1,
              "two_column_pages": len(two), "page_offset": None, "page_offset_support": None,
              "has_labels": False}
    return {}, texts, labels, [], None, "pdftotext", layout


def load_toc(path):
    """A table of contents written by the agent from the book's printed contents page."""
    try:
        with open(path, encoding="utf-8") as f:
            entries = json.load(f)
        return [(1, str(e["title"]), int(e["page"]) - 1) for e in entries]
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise BookError(f"--toc must be a JSON list of {{\"title\", \"page\"}} objects: {e}")


def read_pdf(path, engine="auto", chunk=20, toc=None, columns="auto", page_offset=None):
    order = [engine] if engine != "auto" else ["pymupdf", "pypdf", "pdftotext"]
    result, errors = None, []
    for name in order:
        if name == "pymupdf":
            lib = import_optional("pymupdf") or import_optional("fitz")
            if lib:
                result = read_pdf_pymupdf(path, lib, columns)
        elif name == "pypdf":
            lib = import_optional("pypdf")
            if lib:
                result = read_pdf_pypdf(path, lib)
        elif name == "pdftotext":
            try:
                result = read_pdf_pdftotext(path, columns)
            except BookError as e:
                if e.code == 3:
                    raise
                errors.append(str(e))
        if result:
            break
        if not any(e.startswith(name) or "no PDF extractor" in e for e in errors):
            errors.append(f"{name}: not installed")
    if not result:
        raise BookError("no PDF extractor available (" + "; ".join(errors) + ")")
    info, texts, labels, outline, image_pages, extractor, layout = result
    if page_offset is not None:
        labels = [str(i + 1 - page_offset) if i + 1 > page_offset else f"pdf {i + 1}" for i in range(len(texts))]
    if not toc:
        sections = outline_sections(outline, len(texts), texts, labels) or chunk_pages(len(texts), texts, labels, chunk)
    else:
        # The agent's TOC is trusted as given: no junk filter, any number of entries.
        entries = sorted((e for e in toc if 0 <= e[2] < len(texts)), key=lambda e: e[2])
        if not entries:
            raise BookError("--toc has no entry inside the PDF's page range")
        sections = []
        front = "\n\n".join(f"[p. {labels[i]}]\n{texts[i]}" for i in range(entries[0][2]) if texts[i].strip())
        if len(front) > 500:
            sections.append({"title": "Front matter", "text": front})
        for i, (_, title, start) in enumerate(entries):
            end = entries[i + 1][2] - 1 if i + 1 < len(entries) else len(texts) - 1
            sections.append({"title": title, "text": "\n\n".join(
                f"[p. {labels[j]}]\n{texts[j]}" for j in range(start, max(start, end) + 1) if texts[j].strip())})
        extractor += "+toc"
    layer, empty = text_layer(texts, image_pages)
    head = "\n".join(texts[:12] + texts[-4:])
    meta = {
        "title": clean_title(info.get("title")),
        "authors": [a.strip() for a in re.split(r";|,| and | e ", info.get("author") or "") if a.strip()],
        "language": None,
        "publisher": None,
        "year": None,
        "isbn": find_isbn(head),
        "page_count": len(texts),
        "text_layer": layer,
        "empty_pages": empty,
        "garbled": looks_garbled("\n".join(texts[: min(len(texts), 40)])),
        "columns": layout["columns"],
        "two_column_pages": layout["two_column_pages"],
        # Printed folios found in the running headers; only worth a look without page labels.
        "page_offset": None if layout["has_labels"] else layout["page_offset"],
        "page_offset_support": None if layout["has_labels"] else layout["page_offset_support"],
        "page_markers": "printed" if layout["has_labels"] or page_offset is not None else "pdf",
    }
    m = re.search(r"(?:©|\(c\)|copyright)\s*(\d{4})", head, re.I)
    meta["year"] = m.group(1) if m else None
    return meta, sections, extractor


# ------------------------------------------------------------ DOCX, HTML, text

def read_docx(path):
    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    try:
        z = zipfile.ZipFile(path)
        body = parse_xml(zip_read(z, "word/document.xml"))
    except (zipfile.BadZipFile, KeyError):
        raise BookError("not a valid DOCX")
    levels = {}
    if "word/styles.xml" in z.namelist():
        for st in parse_xml(zip_read(z, "word/styles.xml")).iter(f"{W}style"):
            name = st.find(f"{W}name")
            m = re.match(r"(?i)heading (\d)", name.get(f"{W}val", "")) if name is not None else None
            if m:
                levels[st.get(f"{W}styleId")] = int(m.group(1))
    lines = []
    for p in body.iter(f"{W}p"):
        ppr = p.find(f"{W}pPr")
        level = None
        if ppr is not None:
            style = ppr.find(f"{W}pStyle")
            if style is not None:
                level = levels.get(style.get(f"{W}val"))
            outline = ppr.find(f"{W}outlineLvl")
            if level is None and outline is not None:
                level = int(outline.get(f"{W}val", "8")) + 1
        parts = []
        for node in p.iter():
            if node.tag == f"{W}t" and node.text:
                parts.append(node.text)
            elif node.tag == f"{W}tab":
                parts.append("\t")
            elif node.tag in (f"{W}br", f"{W}cr"):
                parts.append("\n")
        text = "".join(parts).strip()
        if text:
            lines.append(("#" * level + " " + text) if level and level <= 6 else text)
    md = clean_text("\n\n".join(lines))
    meta = {"title": None, "authors": [], "language": None, "publisher": None, "year": None, "isbn": find_isbn(md[:20000])}
    if "docProps/core.xml" in z.namelist():
        core = parse_xml(zip_read(z, "docProps/core.xml"))
        for el in core:
            tag = el.tag.split("}")[-1]
            if tag == "title" and el.text:
                meta["title"] = el.text.strip()
            elif tag == "creator" and el.text:
                meta["authors"] = [el.text.strip()]
            elif tag == "language" and el.text:
                meta["language"] = el.text.strip()
    return meta, split_markdown(md, meta["title"] or "Document"), "docx-stdlib"


def read_html(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        markup = f.read()
    md, first = html_to_markdown(markup)
    m = re.search(r"<title[^>]*>(.*?)</title>", markup, re.I | re.S)
    title = html.unescape(m.group(1)).strip() if m else first
    meta = {"title": title, "authors": [], "language": None, "publisher": None, "year": None, "isbn": find_isbn(md[:20000])}
    return meta, split_markdown(md, title or "Document"), "html-stdlib"


def read_text(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        md = clean_text(f.read())
    title = os.path.splitext(os.path.basename(path))[0]
    m = re.search(r"^# (.+)$", md, re.M)
    meta = {"title": m.group(1).strip() if m else None, "authors": [], "language": None,
            "publisher": None, "year": None, "isbn": find_isbn(md[:20000])}
    return meta, split_markdown(md, meta["title"] or title), "text"


def read_kindle(path):
    exe = shutil.which("ebook-convert")
    if not exe:
        raise BookError("MOBI/AZW needs calibre's ebook-convert (not installed); or send an EPUB/PDF copy")
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "book.epub")
        res = subprocess.run([exe, path, out], capture_output=True)
        err = (res.stdout + res.stderr).decode("utf-8", "replace")
        if res.returncode != 0 or not os.path.exists(out):
            code = 3 if re.search(r"(?i)\bDRM\b", err) else 2
            raise BookError("ebook-convert failed" + (" (DRM)" if code == 3 else "") + f": {err.strip()[-300:]}", code)
        meta, sections, _ = read_epub(out)
    return meta, sections, "calibre+epub-stdlib"


READERS = {
    ".epub": "epub", ".pdf": "pdf", ".docx": "docx", ".html": "html", ".htm": "html",
    ".xhtml": "html", ".md": "text", ".markdown": "text", ".txt": "text",
    ".mobi": "kindle", ".azw": "kindle", ".azw3": "kindle", ".kfx": "kindle",
}


# ------------------------------------------------------------------ driver

def analyse(path, pdf_engine="auto", chunk=20, toc=None, columns="auto", page_offset=None):
    if not os.path.isfile(path):
        raise BookError(f"file not found: {path}")
    ext = os.path.splitext(path)[1].lower()
    kind = READERS.get(ext)
    if not kind:
        raise BookError(f"unsupported format '{ext}' (supported: {', '.join(sorted(READERS))})")
    if kind == "epub":
        meta, sections, extractor = read_epub(path)
    elif kind == "pdf":
        meta, sections, extractor = read_pdf(path, pdf_engine, chunk, toc, columns, page_offset)
    elif kind == "docx":
        meta, sections, extractor = read_docx(path)
    elif kind == "html":
        meta, sections, extractor = read_html(path)
    elif kind == "kindle":
        meta, sections, extractor = read_kindle(path)
    else:
        meta, sections, extractor = read_text(path)

    meta.setdefault("page_count", None)
    meta.setdefault("text_layer", "ok")
    meta.setdefault("empty_pages", 0)
    meta.setdefault("garbled", looks_garbled("\n".join(s["text"] for s in sections[:10])))
    total = sum(len(s["text"]) for s in sections)
    if kind != "pdf" and total < 200:
        meta["text_layer"] = "none"

    listed = []
    for n, s in enumerate(sections, 1):
        listed.append({
            "n": n,
            "title": s["title"],
            "file": f"sections/{n:02d}-{slugify(s['title'])}.md",
            "chars": len(s["text"]),
            "pages": page_span(s["text"]),
            "kind": section_kind(s["title"]),
        })
    manifest = {
        "source": os.path.basename(path),
        "sha256": sha256_of(path),
        "format": ext.lstrip("."),
        "extractor": extractor,
        **{k: meta.get(k) for k in ("title", "authors", "isbn", "language", "year", "publisher",
                                    "page_count", "text_layer", "empty_pages", "garbled", "columns",
                                    "two_column_pages", "page_offset", "page_offset_support", "page_markers")},
        "total_chars": total,
        "approx_tokens": total // 4,
        "sections": listed,
    }
    return manifest, sections


def render_pages(path, pages, out, dpi):
    lib = import_optional("pymupdf") or import_optional("fitz")
    if not lib:
        print("error: render needs PyMuPDF (pip install pymupdf)", file=sys.stderr)
        return 2
    if not (pages and out):
        print("error: render needs --pages and --out", file=sys.stderr)
        return 2
    quiet_mupdf(lib)
    doc = lib.open(path)
    if doc.needs_pass:
        print("error: PDF is password-protected", file=sys.stderr)
        return 3
    os.makedirs(out, exist_ok=True)
    for token in pages.split(","):
        n = int(token)
        if not 1 <= n <= doc.page_count:
            print(f"warning: page {n} out of range 1-{doc.page_count}", file=sys.stderr)
            continue
        target = os.path.join(out, f"p{n}.png")
        doc[n - 1].get_pixmap(dpi=dpi).save(target)
        print(target)
    return 0


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("command", choices=["info", "extract", "render"])
    ap.add_argument("book")
    ap.add_argument("--out", help="output folder for extract (outside the project)")
    ap.add_argument("--pdf-engine", default="auto", choices=["auto", "pymupdf", "pypdf", "pdftotext"])
    ap.add_argument("--chunk-pages", type=int, default=20)
    ap.add_argument("--pages", help="render: comma-separated 1-based PDF pages")
    ap.add_argument("--dpi", type=int, default=130)
    ap.add_argument("--toc", help="PDF only: JSON list of {title, page} (1-based PDF pages) from the printed contents")
    ap.add_argument("--columns", default="auto", choices=["auto", "1", "2"],
                    help="PDF only: read two-column pages column by column (auto: where detected)")
    ap.add_argument("--page-offset", type=int,
                    help="PDF only: printed page = PDF page - N in the [p. N] markers (info reports page_offset)")
    args = ap.parse_args()
    if args.command == "render":
        sys.exit(render_pages(args.book, args.pages, args.out, args.dpi))
    try:
        manifest, sections = analyse(args.book, args.pdf_engine, args.chunk_pages,
                                     load_toc(args.toc) if args.toc else None, args.columns, args.page_offset)
    except BookError as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(e.code)

    if args.command == "info":
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
    else:
        if not args.out:
            print("error: extract needs --out <folder>", file=sys.stderr)
            sys.exit(2)
        if manifest["text_layer"] == "none":
            if manifest["format"] == "pdf":
                print("error: no text layer (scanned or image-only): run OCR first, e.g. "
                      "ocrmypdf --language <lang> in.pdf out.pdf", file=sys.stderr)
            else:
                print("error: no readable text found in the file", file=sys.stderr)
            sys.exit(4)
        sec_dir = os.path.join(args.out, "sections")
        if os.path.isdir(sec_dir):
            for old in os.listdir(sec_dir):
                if old.endswith(".md"):
                    os.remove(os.path.join(sec_dir, old))
        os.makedirs(sec_dir, exist_ok=True)
        for entry, s in zip(manifest["sections"], sections):
            body = s["text"]
            first = re.match(r"#{1,6} (.+)\n", body)
            if first and first.group(1).strip().lower() == entry["title"].strip().lower():
                body = body[first.end():].lstrip()
            with open(os.path.join(args.out, entry["file"]), "w", encoding="utf-8", newline="\n") as f:
                f.write(f"# {entry['title']}\n\n{body}\n")
        with open(os.path.join(args.out, "manifest.json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)
        print(f"{len(sections)} sections, ~{manifest['approx_tokens']} tokens, extractor {manifest['extractor']} -> {args.out}")
    for warning in (
        "text layer partial: some pages have no text (figures or scanned pages)" if manifest["text_layer"] == "partial" else None,
        "text looks garbled (fonts without ToUnicode): try another --pdf-engine, or OCR" if manifest["garbled"] else None,
        "no ISBN found: look on the copyright page" if not manifest["isbn"] else None,
        (f"two columns on {manifest['two_column_pages']} pages: " + (
            "--columns 1 keeps them stitched line by line" if args.columns == "1" else
            "read column by column" + (", running headers dropped" if manifest["extractor"].startswith("pymupdf")
                                       else "") + "; check two body sections"))
        if manifest.get("columns") == 2 else None,
        (f"printed page = PDF page - {manifest['page_offset']} ({manifest['page_offset_support']} pages with a "
         f"folio agree): add --page-offset {manifest['page_offset']} for printed pages in the [p. N] markers")
        if manifest.get("page_offset") is not None and args.page_offset is None else None,
    ):
        if warning:
            print(f"warning: {warning}", file=sys.stderr)


if __name__ == "__main__":
    main()
