"""Reads a finished report (한글 .hwpx or PDF), says what is still wrong in it, and repairs what needs no person.

Every check here is something that once had to be found by eye, version after version, while a government final report was
being finished: contents that name the wrong page, tables cut at a page end, totals that no longer add up, one company
under two names. Nothing in this file draws anything (programs.py shows the results) and nothing knows one program: the
names, words and attachments to hold a report to come in as arguments.

    r = Report("final.hwpx", data)
    check(r, words=[("1:1 멘토링", ["일대일 멘토링"])], annexes=["워크숍 결과물", "출석부"])   # -> [Found, ...]
    fix(data, words=[...])                                 # -> the repaired file, and what was done
    changes(old, new)                                      # -> what one version has and the other does not
    side_by_side(english, korean)                          # -> numbers and names that differ, section by section
"""
from __future__ import annotations

import difflib
import io
import logging
import re
import unicodedata
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date

ROMAN = "ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ"
LATIN = ("I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X")
MARK = "✎"                                     # what the app itself writes where a person still has to write
MAX_XML, MAX_ALL = 80_000_000, 900_000_000     # a file that unpacks to more than this is not a report
PX = 1280                                      # long side of a picture in a report: sharp on paper, light in the file


@dataclass
class Line:
    """One paragraph, or one row of a table with its cells joined by ' | '."""
    text: str
    table: bool = False
    page: int | None = None                    # as printed at the foot of the page


@dataclass
class Found:
    """The result of one check. level: fix (a mistake), look (worth a look), ok (checked, fine), skip (could not check)."""
    code: str
    level: str
    items: list = field(default_factory=list)
    n: int = 0
    info: dict = field(default_factory=dict)


# ---------------------------------------------------------------- small things
_LIGATURES = str.maketrans({"ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl"})


def nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s).translate(_LIGATURES)


def key(s: str) -> str:
    """Text without the spaces and dots that differ between a contents line and its heading."""
    return re.sub(r"[\s·.,()\[\]:\-–]", "", nfc(s)).lower()


def korean(text: str) -> bool:
    return len(re.findall("[가-힣]", text)) > len(text) * .1


def final_sound(word: str) -> bool | None:
    """Whether a word ends in a consonant when read in Korean (받침), so 을 follows it and not 를; None when it cannot be told."""
    w = re.sub(r"[\s.,'’\"”」]+$", "", re.sub(r"\([^()]*\)$", "", word.strip()))
    c = w[-1:]
    if "가" <= c <= "힣":
        return (ord(c) - 44032) % 28 > 0
    if c.isdigit():
        return c in "013678"
    if not c.isascii() or not c.isalpha():
        return False if c == "%" else None
    last = re.split(r"[^A-Za-z]", w)[-1]
    if len(last) > 1 and last.isupper():       # an acronym, read letter by letter: IR 알, KPI 아이
        return c in "LMNR"
    low = last.lower()
    if low in ("ltd", "inc", "corp", "co", "llc"):
        return False
    if low.endswith(("ne", "le", "me", "t", "k", "p", "b", "j", "q")) or low.endswith("g") and not low.endswith("ng"):
        return None                            # Line 라인 but Space 스페이스, Test 테스트 but Market 마켓
    return low.endswith(("l", "m", "n", "ng"))


PARTICLES = {"은": "는", "이": "가", "을": "를", "과": "와", "는": "은", "가": "이", "를": "을", "와": "과"}


def particle(word: str, p: str) -> str:
    """The form of particle `p` that goes after `word`."""
    f = final_sound(word)
    return p if f is None or (p in "은이을과") == f else PARTICLES[p]


# ---------------------------------------------------------------- reading a .hwpx
def _tag(e) -> str:
    return e.tag.rsplit("}", 1)[-1] if isinstance(e.tag, str) else ""


def _text(t) -> str:
    out = t.text or ""
    for c in t:
        out += {"tab": "\t", "lineBreak": "\n", "nbSpace": " ", "fwSpace": " "}.get(_tag(c), "") + (c.tail or "")
    return out


def _paras(e):
    """The paragraphs right inside an element (a cell, a text box), not those nested deeper."""
    for c in e:
        if _tag(c) == "p":
            yield c
        else:
            yield from _paras(c)


def _cell(tc) -> str:
    return " / ".join(s for p in _paras(tc) for s, _ in walk(p))


def walk(p) -> list[tuple[str, bool]]:
    """A paragraph as (text, is a table row): its own text, then its tables row by row and its text boxes."""
    own, out = "", []
    for r in p:
        for c in (r if _tag(r) == "run" else ()):
            n = _tag(c)
            if n == "t":
                own += _text(c)
            elif n == "tbl":
                rows = [[tc for tc in tr if _tag(tc) == "tc"] for tr in c if _tag(tr) == "tr"]
                if len(rows) == 1 and len(rows[0]) == 1:   # a box around some text, not a table
                    out += [x for q in _paras(rows[0][0]) for x in walk(q)]
                else:
                    out += [(" | ".join(_cell(tc) for tc in row), True) for row in rows]
            elif n not in ("ctrl", "pic"):
                out += [x for q in _paras(c) for x in walk(q)]
    own = own.strip()
    return ([(own, False)] if own else []) + out


def _guard(z: zipfile.ZipFile) -> None:
    infos = z.infolist()
    if sum(i.file_size for i in infos) > MAX_ALL or any(i.file_size > MAX_XML for i in infos if i.filename.endswith(".xml")):
        raise ValueError("big")


def _blank(name: str) -> bytes:
    """A one pixel picture of the same kind, to stand in for a real one."""
    from PIL import Image
    kind = {"jpg": "JPEG", "jpeg": "JPEG", "gif": "GIF", "bmp": "BMP", "tif": "TIFF", "tiff": "TIFF"}.get(
        name.rsplit(".", 1)[-1].lower(), "PNG")
    b = io.BytesIO()
    Image.new("RGB", (1, 1), "white").save(b, kind)
    return b.getvalue()


def light(data: bytes) -> bytes:
    """The same document with every picture down to one pixel. Text, tables and page layout read the same from it (a
    picture's size on the page is in the text part), at a fraction of the memory."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as z, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as w:
        _guard(z)
        for i in z.infolist():
            b = _blank(i.filename) if i.filename.startswith("BinData/") else z.read(i)
            w.writestr(i.filename, b, zipfile.ZIP_STORED if i.filename == "mimetype" else zipfile.ZIP_DEFLATED)
    return out.getvalue()


def places(doc) -> tuple[int, list[int], str]:
    """Pages of a .hwpx without 한글: (how many, the printed page number of each body paragraph, why not when it fails)."""
    from hwpx.layout.pages import estimate_pages
    est = estimate_pages(doc)
    if est.pages is None:
        return 0, [], "; ".join(est.unsupported)
    base, number, out, at = 0, 1, [], []
    for p, lines in zip((p for s in doc.sections for p in s.paragraphs), est.lines):
        page = lines[0].page if lines else (at[-1] if at else 0)
        new = [x for x in p.element.iter() if _tag(x) == "newNum" and x.get("numType", "PAGE") == "PAGE"]
        if new:                                # the count starts again on this page
            base, number = page, int(new[-1].get("num") or 1)
            out = [number if q == page else n for n, q in zip(out, at)]
        out.append(page - base + number)
        at.append(page)
    return est.pages, out, ""


# ---------------------------------------------------------------- reading a PDF
FOOT = re.compile(r"^\s*[-–]?\s*(\d{1,3})\s*[-–]?\s*$", re.M)


def pdf_pages(data: bytes, limit: int = 600) -> tuple[list[str], list[bool]]:
    """The text of each page laid out as on paper, and whether each page has a picture on it."""
    from pypdf import PdfReader
    log = logging.getLogger("pypdf")
    was, log.level = log.level, logging.CRITICAL
    try:
        r = PdfReader(io.BytesIO(data))
        texts, pics = [], []
        for p in r.pages[:limit]:
            try:
                texts.append(nfc(p.extract_text(extraction_mode="layout", layout_mode_space_vertically=False) or ""))
            except Exception:  # noqa: BLE001 - a page that cannot be read counts as one without text
                texts.append("")
            try:
                x = (p.get("/Resources") or {}).get_object().get("/XObject")
                pics.append(bool(x and len(x.get_object())))
            except Exception:  # noqa: BLE001
                pics.append(False)
        return texts, pics
    finally:
        log.level = was


class Report:
    """A report to check, read once. Raises ValueError: "type" (not a .hwpx or PDF), "open" (it cannot be opened), "big",
    "scanned" (a PDF of pictures)."""

    def __init__(self, name: str, data: bytes):
        self.name, self.size = nfc(name), len(data)
        self.lines: list[Line] = []
        self.pages, self.why = 0, ""
        self.doc = None                        # a .hwpx opened with python-hwpx, its pictures left out
        self.texts: list[str] = []             # a PDF's pages
        self.pics: list = []                   # .hwpx: [(name, bytes)]; PDF: whether each page has one
        if data[:5] == b"%PDF-":
            self.kind = "pdf"
            self._pdf(data)
        elif data[:2] == b"PK":
            self.kind = "hwpx"
            self._hwpx(data)
        else:
            raise ValueError("type")
        self.text = "\n".join(x.text for x in self.lines)
        self.ko = korean(self.text)

    def _hwpx(self, data: bytes) -> None:
        from hwpx import HwpxDocument
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                _guard(z)
                if not any(n.startswith("Contents/section") for n in z.namelist()):
                    raise ValueError("type")
                self.pics = [(i.filename[8:], i.file_size) for i in z.infolist() if i.filename.startswith("BinData/")]
            self.doc = HwpxDocument.open(light(data))
        except ValueError as e:
            raise ValueError(str(e) if str(e) in ("big", "type") else "open") from e
        except Exception as e:  # noqa: BLE001
            raise ValueError("open") from e
        try:
            self.pages, at, self.why = places(self.doc)
        except Exception as e:  # noqa: BLE001
            self.pages, at, self.why = 0, [], str(e)
        self.at = at
        for i, p in enumerate(p for s in self.doc.sections for p in s.paragraphs):
            self.lines += [Line(nfc(s), t, at[i] if at else None) for s, t in walk(p.element)]

    def _pdf(self, data: bytes) -> None:
        try:
            self.texts, self.pics = pdf_pages(data)
        except Exception as e:  # noqa: BLE001
            raise ValueError("open") from e
        if sum(len(t.strip()) for t in self.texts) < 30 * max(1, min(len(self.texts), 5)):
            raise ValueError("scanned")
        self.pages = len(self.texts)
        feet = [(m := FOOT.findall(t)) and int(m[-1]) or None for t in self.texts]
        # the numbers at the foot, when the pages have them; else counted from the first page
        self.at = feet if sum(x is not None for x in feet) * 2 > len(feet) else list(range(1, len(feet) + 1))
        for t, n in zip(self.texts, self.at):
            self.lines += [Line(s.strip(), False, n) for s in t.splitlines() if s.strip()]

    def where(self, x: Line, width: int = 110) -> tuple[int | None, str]:
        s = re.sub(r"\s+", " ", x.text).strip()
        return x.page, s if len(s) <= width else s[:width - 1] + "…"


# ---------------------------------------------------------------- the contents page
_NUMERAL = rf"^\s*([{ROMAN}]|(?:VIII|VII|VI|IV|IX|III|II|V|X|I)(?=[.|\s]))\s*[.|]?[\s|]*"


def _plain(s: str) -> str:
    return key(re.sub(_NUMERAL, "", s))


def _full(s: str) -> str:
    """A heading with its chapter number kept, written one way: 'Ⅱ | 추진 내용' and 'II. 추진 내용' are the same."""
    m = re.match(_NUMERAL, s)
    if not m:
        return key(s)
    n = ROMAN.index(m[1]) if m[1] in ROMAN else LATIN.index(m[1])
    return f"#{n + 1}#{key(s[m.end():])}"


def _starts(keys: list[str], j: int, k: str) -> bool:
    """Whether the heading k stands at line j, also when it goes on over the next line or two (as it does in a PDF)."""
    s = keys[j]
    for n in (1, 2):
        if not s or len(s) >= len(k) or not k.startswith(s) or j + n >= len(keys):
            break
        s += keys[j + n]
    return s.startswith(k)


def _is_contents(s: str) -> bool:
    return re.sub(r"\s", "", s).lower() in ("목차", "contents", "tableofcontents")


def contents(r: Report):
    """The contents page against the headings: ([(title, page printed there, real page or None)], headings after it).
    For a .hwpx the third value has, per line, the paragraph and where its number stands, so fix() can change it."""
    listed, spots = [], []
    if r.kind == "pdf":
        pages = [i for i, t in enumerate(r.texts[:12]) if any(_is_contents(x) for x in t.splitlines())]
        rest = [Line(s.strip(), False, r.at[i]) for i, t in enumerate(r.texts) if not pages or i > pages[-1]
                for s in t.splitlines() if s.strip()]
        for i in pages:
            for s in r.texts[i].splitlines():
                m = re.match(r"^\s*(.+?)(?:\s*[·.…‥]{3,}\s*|\s{2,})(?:page |p\. ?)?(\d{1,3})\s*$", s, re.I)
                if m:
                    listed.append((m[1].strip(), int(m[2])))
    else:
        on = False
        for q in r.doc.text.iter_paragraphs(where={"body", "cell"}):
            s = q.paragraph.text
            if not on:
                on = _is_contents(s)
                continue
            if not s.strip():
                continue
            m = re.match(r"^(.*?\S)[\s·.…‥]*?(\d{1,3})\s*$", s, re.S)
            if not m:
                break
            listed.append((m[1].strip(" \t·.…"), int(m[2])))
            spots.append((q.paragraph, m.start(2), m.end(2)))
        rest = r.lines
        if listed:                             # from the first heading after the contents on
            start = next((i for i, x in enumerate(rest) if key(listed[0][0]) in key(x.text)), -1)
            last = next((i for i in range(len(rest) - 1, start, -1) if key(rest[i].text) == key(f"{listed[-1][0]}{listed[-1][1]}")),
                        start)
            rest = rest[max(start, last) + 1:]
    out, i = [], 0
    full, plain = [_full(x.text) for x in rest], [_plain(x.text) for x in rest]
    for title, n in listed:
        j = None
        for keys, k in ((full, _full(title)), (plain, _plain(title))):
            if j is None and k:
                j = next((j for j in range(i, len(rest)) if _starts(keys, j, k)), None)
        out.append((title, n, rest[j].page if j is not None else None))
        i = j if j is not None else i
    return out, rest, spots


def _heading(s: str):
    return re.match(r"(\d{1,2})\. ?[^\d\s].{0,45}$", s)


def _check_contents(r: Report) -> list[Found]:
    if r.kind == "hwpx" and not r.pages:
        tall = []
        for t in r.doc.tables.all:
            k = max((c.span[0] for c in t.cells_in(None)), default=1)
            if k > 7:
                tall.append((None, " | ".join(c.text.strip() for c in t.rows[0].cells)[:90]))
        return [Found("pages", "skip", tall[:6], len(tall), {"why": r.why})]
    rows, rest, _ = contents(r)
    if not rows:
        return [Found("toc", "skip")]
    wrong = [(a, f"{h[:60]}", {"toc": n, "real": a}) for h, n, a in rows if a is not None and a != n]
    lost = [(None, h[:60]) for h, n, a in rows if a is None]
    out = [Found("toc", "fix", wrong, len(wrong), {"lines": len(rows)}) if wrong else
           Found("toc", "ok", n=len(rows), info={"lines": len(rows)})]
    if lost:
        out.append(Found("toc_lost", "look", lost, len(lost)))
    if r.kind == "hwpx":
        have = {_plain(h) for h, _, _ in rows}
        numbered = sum(1 for h, _, _ in rows if _heading(h))
        miss = [r.where(x) for x in rest if not x.table and _heading(x.text) and _plain(x.text) not in have]
        if miss and numbered > 3 and len(miss) < numbered:   # contents that list the numbered sections at all
            out.append(Found("toc_miss", "look", miss, len(miss)))
    return out


# ---------------------------------------------------------------- tables: totals, and rows cut at a page end
_UNITS = r"%|건|명|회|점|곳|개|개사|원|주|일"


def _num(s: str) -> float | None:
    m = re.fullmatch(rf"([\d,]+(?:\.\d+)?) ?(?:{_UNITS})?", s.strip())
    try:
        return float(m[1].replace(",", "")) if m else None
    except ValueError:
        return None


def _short(v: float) -> str:
    return f"{v:,.2f}".rstrip("0").rstrip(".")


def _grids(r: Report):
    """Every table as ({(row, col): text}, rows, cols, page)."""
    i = -1
    for s in r.doc.sections:
        for p in s.paragraphs:
            i += 1
            for t in p.element.iter():
                if _tag(t) != "tbl":
                    continue
                grid = {}
                for tr in t:
                    for tc in (tr if _tag(tr) == "tr" else ()):
                        if _tag(tc) != "tc":
                            continue
                        a = next((x for x in tc if _tag(x) == "cellAddr"), None)
                        if a is not None:
                            grid[int(a.get("rowAddr")), int(a.get("colAddr"))] = nfc(_cell(tc)).strip()
                if grid:
                    yield grid, max(x for x, _ in grid) + 1, max(x for _, x in grid) + 1, r.at[i] if r.at else None


def _check_sums(r: Report) -> Found:
    """Totals, averages and unit price x quantity, added up again."""
    bad, seen = [], 0
    for g, rows, cols, page in _grids(r):
        head = {g.get((0, c), ""): c for c in range(cols)}
        top = 1

        def say(row: int, why: tuple) -> None:
            bad.append((page, " | ".join(g.get((row, c), "") for c in range(cols))[:90], {"why": why}))
        for row in range(1, rows):
            name = next((g[row, c] for c in range(cols) if g.get((row, c))), "")
            v = [_num(g.get((row, c), "")) for c in range(cols)]
            if re.search(r"합계|소계|총계|평균|\b(?:sub)?total\b|\baverage\b", name, re.I):
                mean = bool(re.search(r"평균|average", name, re.I))
                for c in range(1, cols):
                    x = [_num(g.get((q, c), "")) for q in range(top, row) if not re.search(r"목표|Target|Goal", g.get((q, 0), ""))]
                    x = [y for y in x if y is not None]
                    if v[c] is None or len(x) < 2 or ("%" in g[row, c] and not mean):
                        continue
                    seen += 1
                    want = sum(x) / len(x) if mean else sum(x)
                    if abs(want - v[c]) > .06:
                        say(row, ("col", g.get((0, c), "") or str(c + 1), _short(want)))
                top = row + 1
            for h, c in head.items():
                if re.fullmatch(r"합계|계|총점|총계|Total", h) and v[c] is not None:
                    x = [y for y in v[:c] if y is not None]
                    if len(x) > 1:
                        seen += 1
                        if not any(abs(sum(x[i:]) - v[c]) < .06 for i in range(len(x) - 1)):
                            say(row, ("row", h, ""))
            if {"단가", "수량", "금액"} <= set(head):
                a, b, m = (v[head[k]] for k in ("단가", "수량", "금액"))
                if None not in (a, b, m):
                    seen += 1
                    if abs(a * b - m) > .5:
                        say(row, ("mul", "", _short(a * b)))
    return Found("sums", "fix" if bad else "ok", bad, len(bad) or seen)


def _room(doc, table) -> int:
    m, size = doc.page.margins(section=table.section), doc.page.size(section=table.section)
    return size.height - m.top - m.bottom - m.header - m.footer


def _body_tables(doc, at: list[int]):
    """Each table standing in the text itself, with the pages it starts and ends on: (table, first, last)."""
    paras = [p for s in doc.sections for p in s.paragraphs]
    for i, p in enumerate(paras):
        for t in p.tables:
            first = at[i] if at else None
            last = first
            if at and i + 1 < len(paras) and not paras[i + 1].page_break and at[i + 1] >= first:
                last = at[i + 1]
            yield t, first, last


def _title(t) -> str:
    return " | ".join(re.sub(r"\s+", " ", c.text).strip() for c in t.rows[0].cells)[:90]


def _check_cut(r: Report) -> Found:
    """Tables that lose text at a page end: a row cut through its middle, or a table fixed in place that is taller than a
    page, whose lower part is simply not printed."""
    bad, n = [], 0
    for t, first, last in _body_tables(r.doc, r.at):
        n += 1
        if t.treat_as_char:
            if t.height > _room(r.doc, t):
                bad.append((first, _title(t), {"why": "lost"}))
        elif t.page_split == "CELL" and t.row_count > 1 and first is not None and last > first:
            bad.append((first, _title(t), {"why": "cut"}))
    return Found("cut", "fix" if bad else "ok", bad, len(bad) or n)


# ---------------------------------------------------------------- the text itself
_LEFT = re.compile(rf"{MARK}|작성 ?필요|(?:추후|나중에) ?(?:작성|입력|보완|추가|업데이트)|삽입 ?위치|확인 ?필요|작성해 ?주세요|"
                   r"\bTBD\b|\bTBC\b|\bXXX+\b|filename|○○|\?\?|[Ll]orem ipsum|\bto be (?:confirmed|added|updated)\b")
_DAY = "월화수목금토일"
_WORD = r"A-Za-zÀ-ÿ0-9'’&+-"
_IDS = {"rrn": r"(?<!\d)\d{6} ?- ?[1-4]\d{6}(?!\d)", "nric": r"(?<!\w)[STFGM]\d{7}[A-Z](?!\w)", "passport": r"(?<!\w)[A-Z]{1,2}\d{7,8}(?!\w)"}


def _check_left(r: Report) -> Found:
    x = [r.where(x) for x in r.lines if _LEFT.search(x.text)]
    return Found("left", "fix" if x else "ok", x, len(x))


def _check_glued(r: Report) -> Found:
    x = [r.where(x) for x in r.lines if not x.table and re.search(r"\S\s?[◦□■]\s?\S", x.text[1:])] if r.kind == "hwpx" else []
    return Found("glued", "fix" if x else "ok", x, len(x))


def _check_numbers(r: Report) -> Found:
    """1. 2. 3. of the sections in a chapter: none twice, none left out."""
    prev, last, bad, n = 0, "", [], 0
    if r.kind == "pdf":                        # a line of a PDF may be the middle of a sentence
        return Found("numbers", "skip")
    skip = {(h, p) for h, p, _ in contents(r)[0]}
    for x in r.lines:
        m = None if x.table else _heading(x.text)
        if not m or x.text == last or any(key(x.text) == key(f"{h}{p}") for h, p in skip):
            continue
        n += 1
        k, last = int(m[1]), x.text
        if k not in (1, prev + 1):
            bad.append((x.page, x.text[:60], {"after": prev}))
        prev = k
    return Found("numbers", "fix" if bad else "ok", bad, len(bad) or n)


def _check_particles(r: Report) -> Found:
    """을 or 를 after any word; the other particles only after a foreign one, where they are easily got wrong."""
    bad = []
    for x in r.lines:
        for m in re.finditer(r"([A-Za-z0-9가-힣][^\s()]*(?:\([^()]*\))?)(을|를|은|는|이|가|과|와)(?=[\s,.]|$)", x.text):
            w, p = m[1], m[2]
            if p not in "을를" and not re.search(r"[A-Za-z](?:\([^()]*\))?$", w):
                continue
            if particle(w, p) != p and not re.search(r"(?:가|마|노|고|겨)을$", w + p):   # 가을, 마을 ... end in 을 themselves
                a = max(0, m.start() - 24)
                bad.append((x.page, ("…" if a else "") + x.text[a:m.end() + 6].strip(), {"to": particle(w, p)}))
    return Found("particles", "look" if bad else "ok", bad, len(bad))


def _check_days(r: Report) -> Found:
    """(수) after a date is the day that date falls on."""
    years = Counter(re.findall(r"(20\d\d)[.년]", r.text)).most_common(1)
    bad, n = [], 0
    for x in r.lines if years else ():
        for m in re.finditer(rf"(?:(20\d\d)[.년] ?)?(\d{{1,2}})[.월] ?(\d{{1,2}})[.일] ?\(([{_DAY}])\)", x.text):
            n += 1
            try:
                w = _DAY[date(int(m[1] or years[0][0]), int(m[2]), int(m[3])).weekday()]
            except ValueError:
                w = ""
            if w != m[4]:
                bad.append((x.page, m[0], {"to": w}))
    return Found("days", "fix" if bad else "ok", bad, len(bad) or n)


def _check_variants(r: Report) -> Found:
    """One name written two ways: PnP and PNP, Miro Board and MiroBoard."""
    groups = defaultdict(Counter)
    for x in r.lines:
        for w in re.findall(rf"(?<![{_WORD}/@.])[A-Z][{_WORD}]*(?: [A-Z&][{_WORD}]*)*(?![{_WORD}]*[/@.][a-z])", x.text):
            w = w.rstrip("-+&'’ ")
            if r.ko or not (" " in w and w.isupper()):   # an English report sets its titles in capitals
                groups[re.sub(r"\W", "", w.replace("&", "and")).lower()][w] += 1
    bad = [(None, " / ".join(f"{w} ({n})" for w, n in c.most_common())) for k, c in groups.items() if len(c) > 1 and len(k) > 2]
    return Found("variants", "look" if bad else "ok", bad, len(bad))


_SMALL = set("a an and as at by for from in into of on or per the to via vs with".split())


def _check_english(r: Report) -> Found | None:
    if not r.ko:
        return None
    bad = []
    for x in r.lines:
        for m in re.finditer(r"(?:[A-Za-z][A-Za-z'’\-]*[,:]? ){5,}[A-Za-z]+", x.text):
            plain = [w for w in re.findall(r"(?<![A-Za-z'’\-])[a-z][a-z'’\-]*", m[0]) if w not in _SMALL]
            if len(plain) > 1:                 # a sentence, not a name, a job title or a list of companies
                bad.append((x.page, m[0][:110]))
    return Found("english", "look" if bad else "ok", bad, len(bad))


def _pattern(word: str) -> str:
    return r"(?<![A-Za-z가-힣0-9])" + re.escape(word) + (r"(?![A-Za-z0-9])" if word[-1:].isascii() else "")


def _check_words(r: Report, words: list) -> Found | None:
    if not words:
        return None
    bad = []
    keep = [ok for ok, _ in words if ok]
    for ok, others in words:
        for w in others:
            for x in r.lines:
                s = x.text
                for k in keep:                 # "Alpha (Beta)" is right as it stands even when Beta alone is not
                    if w in k:
                        s = s.replace(k, "\0" * len(k))
                if re.search(_pattern(w), s):
                    bad.append((*r.where(x, 80), {"from": w, "to": ok}))
    return Found("words", "fix" if bad else "ok", bad, len(bad))


def _check_annexes(r: Report, annexes: list) -> Found | None:
    calls = Counter()
    for m in re.finditer(r"(?:별첨|붙임|Annex) ?(\d+(?:[·,~ ]+\d+)*)", r.text):
        calls.update(int(n) for n in re.findall(r"\d+", m[1]) if int(n) < 100)
    if not calls and not annexes:
        return None
    if annexes:
        bad = [(None, "", {"no": n, "why": "nofile"}) for n in sorted(calls) if n > len(annexes)]
        look = [(None, a, {"no": n, "why": "nocall"}) for n, a in enumerate(annexes, 1) if n not in calls]
        return Found("annexes", "fix" if bad else "look" if look else "ok", bad + look, len(bad + look) or len(annexes))
    gaps = [(None, "", {"no": n, "why": "gap"}) for n in range(1, max(calls)) if n not in calls]
    return Found("annexes", "look" if gaps else "ok", gaps, len(gaps) or len(calls))


def _check_ids(r: Report) -> Found:
    """Numbers that identify a person must not leave the office. Only the kind and the page are reported, never the number."""
    n = Counter()
    for x in r.lines:
        for k, rx in _IDS.items():
            c = len(re.findall(rx, x.text))
            if c:
                n[k, x.page] += c
    bad = [(p, "", {"id": k, "n": c}) for (k, p), c in sorted(n.items(), key=lambda a: (a[0][1] or 0))]
    return Found("ids", "fix" if bad else "ok", bad, sum(n.values()))


def _check_colours(r: Report) -> list[Found]:
    """Highlights, text in colour and tracked changes: what a draft has and a final does not."""
    out = []
    marks = [(None, h.text.strip()[:90]) for h in r.doc.text.highlights if (h.text or "").strip()]
    colour, seen = {}, defaultdict(list)
    for h in getattr(r.doc, "_root").headers:
        for c in h.element.iter():
            if _tag(c) == "charPr":
                colour[c.get("id")] = (c.get("textColor") or "").upper()
    tracked = link = False
    for s in r.doc.sections:
        for x in s.element.iter():
            t = _tag(x)
            if t in ("insertBegin", "deleteBegin"):
                tracked = True
            elif t == "run":
                c, v = colour.get(x.get("charPrIDRef"), ""), ""
                for y in x:
                    if _tag(y) == "ctrl":      # a link has its own colour, and that is as it should be
                        for z in y:
                            link = z.get("type") == "HYPERLINK" if _tag(z) == "fieldBegin" else link and _tag(z) != "fieldEnd"
                    elif _tag(y) == "t" and not link:
                        v += _text(y)
                if v.strip() and c not in ("", "#000000", "#FFFFFF", "NONE") and _bright(c):
                    seen[c].append(v.strip())
    out.append(Found("marks", "fix" if marks or tracked else "ok", marks, len(marks) + tracked, {"tracked": tracked}))
    items = [(None, " / ".join(re.sub(r"\s+", " ", y)[:40] for y in v[:4]), {"colour": c, "n": len(v)}) for c, v in
             sorted(seen.items(), key=lambda a: -len(a[1]))]
    out.append(Found("colours", "look" if items else "ok", items, sum(len(v) for v in seen.values())))
    return out


def _bright(c: str) -> bool:
    """A colour someone would see as one (dark greys and near blacks are ink)."""
    try:
        r, g, b = (int(c[i:i + 2], 16) for i in (1, 3, 5))
    except ValueError:
        return False
    return max(r, g, b) - min(r, g, b) > 60


def _check_pictures(r: Report) -> Found | None:
    if r.kind == "pdf":
        return None
    total = sum(s for _, s in r.pics)
    heavy = [s for _, s in r.pics if s > 1_000_000]
    level = "look" if total > 50_000_000 or len(heavy) > 9 else "ok"
    return Found("pictures", level, [], len(r.pics), {"mb": round(total / 1e6), "heavy": len(heavy)})


def _check_blank(r: Report) -> Found | None:
    if r.kind == "pdf":
        bad = [(n, "") for t, n, p in zip(r.texts, r.at, r.pics) if not p and not FOOT.sub("", t).strip()]
    elif r.pages and r.at:
        used, paras = set(), [p for s in r.doc.sections for p in s.paragraphs]
        for i, (p, n) in enumerate(zip(paras, r.at)):
            if p.text.strip() or any(_tag(x) in ("tbl", "pic", "rect", "container", "equation", "ole", "chart") for x in p.element.iter()):
                end = r.at[i + 1] if i + 1 < len(paras) and not paras[i + 1].page_break and r.at[i + 1] >= n else n
                used |= set(range(n, end + 1))
        bad = [(n, "") for n in sorted(set(r.at) - used)]
    else:
        return None
    return Found("blank", "fix" if bad else "ok", bad, len(bad))


ORDER = ("left", "toc", "toc_lost", "toc_miss", "pages", "cut", "sums", "numbers", "words", "annexes", "days", "ids", "marks",
         "glued", "blank", "variants", "particles", "english", "colours", "pictures")


def check(r: Report, words: list = (), annexes: list = ()) -> list[Found]:
    """Every check, mistakes first. words: [(the form to use, [forms to change])]; annexes: the titles, in order."""
    out: list = [_check_left(r), *_check_contents(r), _check_numbers(r), _check_glued(r), _check_words(r, list(words)),
                 _check_annexes(r, list(annexes)), _check_ids(r), _check_blank(r), _check_variants(r), _check_english(r)]
    if r.ko:
        out += [_check_days(r), _check_particles(r)]
    if r.kind == "hwpx":
        out += [_check_cut(r), _check_sums(r), *_check_colours(r), _check_pictures(r)]
    rank = {"fix": 0, "look": 1, "skip": 2, "ok": 3}
    return sorted((f for f in out if f), key=lambda f: (rank[f.level], ORDER.index(f.code)))


# ---------------------------------------------------------------- repairs
def swaps(text: str, words: list) -> list[tuple[int, int, str, str]]:
    """Where a text uses a form that was settled against, last one first: (start, end, the right form, the form found). The
    particle after a name is part of it, so it changes along when the new name ends in another sound."""
    change = {nfc(w): nfc(ok) for ok, others in words for w in others if ok and w and w != ok}
    if not change:
        return []
    keep = {nfc(ok) for ok, _ in words if ok}
    out = []
    for m in re.finditer("|".join(_pattern(w) for w in sorted(keep | set(change), key=len, reverse=True)), text):
        if m[0] not in change:
            continue
        new, end = change[m[0]], m.end()
        t = re.match(r"(은|는|이|가|을|를|과|와)(?=[\s,.)」]|$)", text[end:])
        if t:
            new, end = new + particle(new, t[1]), end + 1
        out.append((m.start(), end, new, m[0]))
    return out[::-1]


def rewrite(text: str, words: list) -> str:
    """A plain text with every settled form in place."""
    for a, b, new, _ in swaps(text, words):
        text = text[:a] + new + text[b:]
    return text


def _rewrite(doc, words: list) -> Counter:
    """The same for a whole document, each run keeping its look."""
    done: Counter = Counter()
    if any(others for _, others in words):
        for q in doc.text.iter_paragraphs():
            for a, b, new, old in swaps(q.paragraph.text, words):
                q.paragraph.replace_range(a, b, new)
                done[old] += 1
    return done


def tidy_tables(doc, every: bool = False) -> int:
    """No table loses text at a page end: a small one moves to the next page whole, a long one breaks between rows and shows
    its header row again, one fixed in place but taller than the page is let go. A table that already breaks between rows stays
    as someone set it; `every` settles those too, for a file just made. Returns how many changed."""
    n = 0
    for s in doc.sections:
        for p in s.paragraphs:
            for t in p.tables:
                before = (t.treat_as_char, t.page_split, t.repeat_header)
                room = _room(doc, t)
                if t.treat_as_char:
                    if t.height <= room:
                        continue
                    t.set_treat_as_char(False)
                elif t.page_split != "CELL" and not every:
                    continue
                t.page_split = "NONE" if t.row_count <= 10 and t.height < room * .5 else "TABLE"
                first = t.rows[0].cells
                if t.row_count > 3 and all(c.text.strip() and c.span[0] == 1 for c in first) and any(
                        c.border_fill and c.border_fill.fill not in (None, "#FFFFFF") for c in first):
                    t.set_header_rows(1, repeat=True)
                n += before != (t.treat_as_char, t.page_split, t.repeat_header)
    return n


def number_contents(doc) -> int:
    """Puts the real page numbers into a contents page that has other ones. Returns how many lines changed."""
    r = Report.__new__(Report)
    r.kind, r.doc = "hwpx", doc
    r.pages, r.at, r.why = places(doc)
    if not r.pages:
        return 0
    r.lines = [Line(nfc(s), t, r.at[i]) for i, p in enumerate(p for s in doc.sections for p in s.paragraphs)
               for s, t in walk(p.element)]
    rows, _, spots = contents(r)
    n = 0
    for (_, listed, real), (p, a, b) in zip(rows, spots):
        if real is not None and real != listed:
            p.replace_range(a, b, str(real))
            n += 1
    return n


def _smaller(b: bytes) -> tuple[bytes, bool] | None:
    """A picture at report size as (bytes, now a JPEG), or None when it is fine as it is."""
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(b))
        if len(b) < 150_000 and max(im.size) <= PX:
            return None
        if im.format == "JPEG":
            im.draft("RGB", (PX, PX))
        im.load()
    except Exception:  # noqa: BLE001 - not a picture Pillow knows: left alone
        return None
    keep = {k: im.info[k] for k in ("exif", "icc_profile") if im.info.get(k)}
    clear = im.mode in ("RGBA", "LA", "P") and im.convert("RGBA").getextrema()[3][0] < 255
    im.thumbnail((PX, PX))
    o = io.BytesIO()
    if clear:
        im.save(o, "PNG")
    else:
        im.convert("RGB").save(o, "JPEG", quality=82, **keep)
    return (o.getvalue(), not clear) if o.tell() < len(b) * .9 else None


def fix(data: bytes, words: list = (), tables: bool = True, toc: bool = True, pictures: bool = True) -> tuple[bytes, dict]:
    """The .hwpx with everything repaired that needs no person, and what was done: {"words": Counter, "tables": n, "toc": n,
    "pictures": n, "before": bytes, "after": bytes}. Text, tables and pictures otherwise stay exactly as they were."""
    from hwpx import HwpxDocument
    doc = HwpxDocument.open(light(data))
    done = {"words": _rewrite(doc, list(words)), "tables": 0, "toc": 0, "pictures": 0, "before": len(data)}
    if tables:
        done["tables"] = tidy_tables(doc)
    if toc:                                    # last: names and tables move the pages
        done["toc"] = number_contents(doc)
    thin = io.BytesIO()
    doc.save(thin)
    del doc
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as z, zipfile.ZipFile(thin) as t, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as w:
        names, moved = set(t.namelist()), {}
        listing = t.read("Contents/content.hpf").decode("utf-8")
        kept = {}
        for i in z.infolist():                 # the pictures come from the original, smaller when they are big
            if not i.filename.startswith("BinData/") or i.filename not in names:
                continue
            small = _smaller(z.read(i)) if pictures else None
            if small is None:
                continue
            new = i.filename
            if small[1] and not re.search(r"\.jpe?g$", new, re.I):   # now a JPEG: its name and type say so
                new = re.sub(r"\.\w+$", ".jpg", new)
                if new in names:
                    continue
                item = re.search(rf'<opf:item [^>]*href="{re.escape(i.filename)}"[^>]*>', listing)
                if not item:
                    continue
                line = re.sub(r'media-type="[^"]*"', 'media-type="image/jpg"', item[0]).replace(i.filename, new)
                listing = listing.replace(item[0], line)
            moved[i.filename], kept[i.filename] = new, small[0]
        done["pictures"] = len(kept)
        for i in t.infolist():
            n = i.filename
            if n.startswith("BinData/"):
                b = kept.pop(n, None)
                w.writestr(moved.get(n, n), b if b is not None else z.read(n), zipfile.ZIP_STORED)
            else:
                w.writestr(n, listing.encode("utf-8") if n == "Contents/content.hpf" else t.read(i),
                           zipfile.ZIP_STORED if n == "mimetype" else zipfile.ZIP_DEFLATED)
    done["after"] = out.tell()
    return out.getvalue(), done


# ---------------------------------------------------------------- two files side by side
def _units(r: Report) -> list[tuple[str, int | None]]:
    """What is compared between two versions: a paragraph or a table row; for a PDF a sentence, wherever its lines break."""
    if r.kind == "hwpx":
        return [(re.sub(r"\s+", " ", x.text), x.page) for x in r.lines]
    out = []
    for t, n in zip(r.texts, r.at):
        for block in re.split(r"\n\s*\n", FOOT.sub("", t)):
            for u in re.split(r"(?<=[.!?])\s+(?=[A-Z가-힣•◦□])|\s{3,}(?=\S)|\n(?=\s*(?:[•◦□※-]|\d+\. ))", block):
                u = re.sub(r"\s+", " ", u).strip()
                if u:
                    out.append((u, n))
    return out


def changes(a: Report, b: Report) -> list[dict]:
    """What changed from a to b, in b's order: {"old", "new", "page"} with old or new empty for text that is only in one."""
    if a.kind != b.kind:                       # lines break differently in the two: look each up in the other's whole text
        out = []
        for one, other, side in ((a, b, "old"), (b, a, "new")):
            whole = re.sub(r"[^\w]", "", nfc(other.text))
            for u, page in _units(one):
                for part in u.split(" | "):
                    k = re.sub(r"[^\w]", "", part)
                    if len(k) > 3 and k not in whole:
                        out.append({"old": "", "new": "", "page": page, side: part})
        return out
    A, B = _units(a), _units(b)
    ca, cb = Counter(x for x, _ in A), Counter(x for x, _ in B)
    out = []
    for op, i, j, u, v in difflib.SequenceMatcher(None, [x for x, _ in A], [x for x, _ in B], autojunk=False).get_opcodes():
        if op == "equal":
            continue
        old = [x for x in A[i:j] if not cb[x[0]]]   # text that only moved is not a change
        new = [x for x in B[u:v] if not ca[x[0]]]
        if old and new and len(old) * len(new) <= 900:   # a line that was edited stands beside what it was
            for x in list(new):
                near = max(old, key=lambda y: difflib.SequenceMatcher(None, y[0], x[0]).ratio(), default=None)
                if near and difflib.SequenceMatcher(None, near[0], x[0]).ratio() > .55:
                    out.append({"old": near[0], "new": x[0], "page": x[1]})
                    old.remove(near)
                    new.remove(x)
        out += [{"old": x, "new": "", "page": n} for x, n in old] + [{"old": "", "new": x, "page": n} for x, n in new]
    return out


_MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
_MONTH = (r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|"
          r"dec(?:ember)?)(?![a-z])\.?")
_DAYS = (r"\d{1,2}(?:st|nd|rd|th)?(?:\s*(?:-|,|&|to|and)\s*(?:(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*,?\s+)?\d{1,2}(?:st|nd|rd|th)?"
         r"(?!\d))*")                          # 9, 16 and 23 (November)
_TIMES = {"조": 10 ** 12, "억": 10 ** 8, "천만": 10 ** 7, "백만": 10 ** 6, "만": 10 ** 4, "billion": 10 ** 9, "bn": 10 ** 9, "million": 10 ** 6,
          "mn": 10 ** 6, "m": 10 ** 6, "thousand": 1000, "k": 1000}


def _count(n: str, unit: str = "") -> float:
    return float(n.replace(",", "")) * _TIMES.get(unit.lower(), 1)


def numbers(text: str, ko: bool = True) -> dict[str, str]:
    """The numbers and dates in a text, written one way whatever its language, each with how the text itself has it:
    '2 November' and '11. 2.' are both 11/2, '500만' and '5 million' both 5000000."""
    found: dict[str, str] = {}

    def put(said: str, m, *days) -> str:
        for d in days:
            if d and 1 <= int(m) <= 12 and 1 <= int(d) <= 31:
                found.setdefault(f"{int(m)}/{int(d)}", re.sub(r"\s+", " ", said).strip())
        return " "

    def listed(said: str, days: str, month: str) -> str:
        d, rest = re.findall(r"\d+", days), ""
        if "," in days and not re.search(r"-|&|to|and", days):   # 'Day 13, 19 November': the first is not a day of the month
            rest, d, said = " ".join(d[:-1]), d[-1:], said[days.rindex(",") + 1:] if said.startswith(days) else said
        return put(said, _MONTHS[month.lower()[:3]], *d) + rest + " "

    def big(m) -> str:                         # 5 million, 5M, 1억 2,000만
        n = _count(m[1], m[2] or m[3]) + (_count(m[4], m[5]) if m.re.groups > 3 and m[4] else 0)
        found.setdefault(f"{n:.0f}", m[0].strip())
        return " "
    t = FOOT.sub(" ", text.replace("–", "-").replace("~", "-"))
    t = re.sub(r"(?i)(?<!\w)(?:pages?|p\.) ?\d+(?:[\s,&-]+\d+(?!\d*(?:\.\d|\s*[a-z%])))*", " ", t)
    t = re.sub(rf"(?<![\w.])({_DAYS})\s+{_MONTH}", lambda m: listed(m[0], m[1], m[2]), t, flags=re.I)
    t = re.sub(rf"(?<!\w){_MONTH}\s+(\d{{1,2}}(?!\d)(?:\s*(?:-|to)\s*\d{{1,2}}(?!\d))?)", lambda m: listed(m[0], m[2], m[1]), t, flags=re.I)
    if ko:                                     # in English '8.5.' is a number that ends its sentence
        t = re.sub(r"(?<![\d.])(\d{1,2})\.\s?(\d{1,2})\.(?!\d)(?:\s*-\s*(\d{1,2})\.(?!\s?\d))?",
                   lambda m: put(m[0].replace("-", "~"), m[1], m[2], m[3]) if int(m[1]) < 13 and int(m[2]) < 32 else m[0], t)
        t = re.sub(r"(\d{1,2})월\s*(\d{1,2})일", lambda m: put(m[0], m[1], m[2]), t)
        t = re.sub(r"(?<!\d)\d{1,2}월", " ", t)          # a month alone is a word in the other language
        t = re.sub(r"(?<![\w.])(\d[\d,]*(?:\.\d+)?)\s?(?:(조|억|천만|백만)|(만)(?![족나남료]))(?:\s?(\d[\d,]*)\s?(억|만))?", big, t)
    t = re.sub(r"(?<![A-Za-z])(?:SGD|USD|KRW|EUR|S\$|US\$)\s?(?=\d)", " ", t)
    t = re.sub(r"(?i)(?<![\w.])(\d[\d,]*(?:\.\d+)?)(?:\s?(billion|bn|million|mn|thousand)|(m|k))(?![\w²-])", big, t)
    for n in re.findall(r"(?<![\w.])\d[\d,]*(?:\.\d+)?%?", t):
        n = n.rstrip(",.")
        found.setdefault(re.sub(r"\.0+$", "", n.replace(",", "")), n)
    return found


def apart(a: dict[str, str], b: dict[str, str]) -> tuple[list[str], list[str]]:
    """What only one of two numbers() has, as it is written there; single digits left out, they are everywhere."""
    return tuple(list(dict.fromkeys(x[n] for n in sorted(x.keys() - y.keys(), key=lambda n: (len(n), n)) if not re.fullmatch(r"\d", n)))
                 for x, y in ((a, b), (b, a)))


@dataclass
class Part:
    """One numbered section of a report: Ⅱ-3 and its text."""
    chapter: int
    no: int
    title: str
    text: str = ""
    page: int | None = None

    @property
    def name(self) -> str:
        return f"{ROMAN[self.chapter - 1]}-{self.no}" if self.no else ROMAN[self.chapter - 1]


def _chapter(s: str) -> tuple[int, str] | None:
    m = re.match(rf"^\s*(?:([{ROMAN}])|(VIII|VII|VI|IV|IX|III|II|V|X|I)(?=\.|\s*\||\s{{2,}}))\s*[.|]?[\s|]*(\S.{{1,70}})$", s)
    if not m:
        return None
    return (ROMAN.index(m[1]) + 1 if m[1] else LATIN.index(m[2]) + 1), m[3].strip(" |")


def _plain(s: str) -> str:
    """A heading in a PDF as it reads: letters set far apart are words again, and what stands off to its right is left out."""
    s = re.sub(r"^(\d{1,2}\.)\s+", r"\1 ", re.split(r"(?<=[^.\s])\s{6,}", s.strip())[0])
    bits = s.split()
    if len(bits) > 7 and sum(len(b) == 1 for b in bits) > .8 * len(bits):
        return " ".join("".join(w.split()) for w in re.split(r"\s{2,}", re.sub(r"^(\d{1,2}\.) ", r"\1  ", s)))
    return re.split(r"\s{4,}", s)[0]


def parts(r: Report) -> list[Part]:
    """The report cut at its chapter and section headings (Ⅱ, then 3.), so two languages can be laid side by side."""
    top: set[int] = set()                      # in a report laid out like slides: the lines at the head of a page
    if r.kind == "hwpx":
        lines = contents(r)[1]
    else:
        toc = {i for i, t in enumerate(r.texts[:12]) if any(_is_contents(x) for x in t.splitlines())}
        pages = [[Line(s.strip(), False, r.at[i]) for s in t.splitlines() if s.strip()] for i, t in enumerate(r.texts) if i not in toc]
        lines = [x for page in pages for x in page]
        if sum(bool(page and _chapter(_plain(page[0].text))) for page in pages) > .4 * len(pages):
            top = {id(x) for page in pages for x in page[:4]}
    listed = {key(re.sub(r"^\s*\d{1,2}\.\s*", "", h)) for h, *_ in contents(r)[0]}
    out: list[Part] = []
    chapter, no, title = 0, 0, ""
    for x in lines:
        head = x.text if r.kind == "hwpx" else _plain(x.text)
        c = _chapter(x.text) or _chapter(head)
        if c and c[0] in (chapter, chapter + 1):
            if c[0] != chapter:
                chapter, no, title = c[0], 0, c[1]
                out.append(Part(chapter, 0, title, "", x.page))
            continue                           # the chapter's name again at the top of a page
        m = None if x.table or not chapter or (top and id(x) not in top) else re.match(r"^(\d{1,2})\. ?([^\d\s].{1,70})$", head)
        if m:
            n, t = int(m[1]), m[2].strip()
            if n == no and key(t) == key(title):
                continue                       # the section's name again at the top of a page
            if n == no + 1 or (top and n >= no) or (len(key(t)) > 2 and key(t) in listed):   # a wrong number is still a heading
                no, title = n, t
                out.append(Part(chapter, no, title, "", x.page))
                continue
        if re.match(r"^\[?(?:별첨|붙임|Annex) ?1\b", x.text) and chapter > 2:
            break                              # the attachments have an order of their own
        if out:
            out[-1].text += x.text + "\n"
    return [p for p in out if p.no or p.text.strip()]


_COMMON = set("Programme Program Demo Day Session Sessions Track Week Weekly Workshop Workshops Report Reports Overview Summary "
              "Results Main Key Market Mentor Mentors Mentoring Investor Investors Business Startup Startups Company Companies "
              "Operations Operating Schedule Event Venue Before After Final Total The For And Our All At In Of On To A An "
              "Southeast Asia Korea Korean Singapore Matching Support Team Item Detail Status Completed Target Actual Goals Goal "
              "Monday Tuesday Wednesday Thursday Friday Partner Partners Manager Director Founder Founding Head Lead Officer "
              "Associate Senior Managing General Account Chief Networking Lunch Pitch Deck Clinic Floor Plan Booth Registration "
              "Counter Cover Stage Potential Growth Room Rooms Private Meeting Audience Combined Round See Annex Appendix "
              "January February March April May June July August September October November December".split())


# Section titles say the same thing in both languages: a word on the left and one on the right are one topic
_TOPICS = [(re.compile(a, re.I), re.compile(b, re.I)) for a, b in (
    ("overview|background", "개요"), ("booth|exhibition", "부스|전시"), ("objective|goal", "목표"), ("selection", "선발|선정"), ("schedule|timeline|calendar", "일정"),
    ("change", "변경"), ("KPI|deliverable", "KPI|과업|지표"), ("workshop|curriculum", "워크숍|교육"), ("mentor", "멘토"),
    ("matching", "매칭"), ("MVP|\\bbuilt\\b|prototype", "MVP|제작 ?결과|시제품"), ("investment|follow-up progress", "투자"), ("partners?\\b|collaborat", "협력기관"), ("attendance|participation", "참여 ?현황|출석"),
    ("regist|guest", "등록|참석자|참가자"), ("output|recording|deliverable", "산출물|녹화"), ("feedback|satisfaction|survey", "만족도|설문"),
    ("keynote", "기조연설"), ("award|top compan|winner", "우수"), ("venue|floor", "장소|행사장"), ("facilit", "시설"), ("support", "지원"),
    ("team|staff|people", "인력"), ("budget|cost", "사업비|예산"), ("issue|lesson", "문제점|개선"), ("next step|follow-up plan", "향후|사후"))]


def _topics(title: str) -> set[int]:
    return {i for i, pair in enumerate(_TOPICS) for x in pair if x.search(title)}


def _tokens(p: Part, ko: bool) -> set[str]:
    return set(numbers(p.text, ko)) | {w.lower() for w in re.findall(r"(?<![A-Za-z])[A-Z][A-Za-z]{2,}", p.text) if w not in _COMMON}


def _pairs(pa: list[Part], pb: list[Part], a_ko: bool, b_ko: bool) -> dict[int, int]:
    """Which section of b is which of a, inside each chapter: by the numbers and names they share, then by their number."""
    ta, tb = [_tokens(p, a_ko) for p in pa], [_tokens(p, b_ko) for p in pb]
    scores = []
    for i, p in enumerate(pa):
        for j, q in enumerate(pb):
            if p.chapter != q.chapter or bool(p.no) != bool(q.no):
                continue
            small = min(len(ta[i]), len(tb[j]))
            s = len(ta[i] & tb[j]) / small if small > 4 else 0
            x, y = (_topics(p.title), _topics(q.title)) if a_ko != b_ko else (set(), set())
            if x and y and not x & y:          # plainly about something else, whatever company names they share
                continue
            s += .4 if x & y else 0
            if s < .35 and p.no != q.no:
                continue
            scores.append((s + (.2 if p.no == q.no else 0), -i, -j))
    out: dict[int, int] = {}
    for _, i, j in sorted(scores, reverse=True):
        if -i not in out and -j not in out.values():
            out[-i] = -j
    return out


def names_missing(english: str, other: str, whole: str = "") -> list[str]:
    """Names in the English text (two words or more, each with a capital) of which the other text has no part. A phrase whose
    words `whole`, the full English text, also writes without a capital is no name: 'Customer Validation'."""
    there, plain = key(other), set(re.findall(r"(?<![\w'’-])[a-z][a-z'’-]+", whole or english))

    def common(w: str) -> bool:
        w = re.sub(r"['’]s?$", "", w.lower())
        return len(w) < 3 or bool({w, w + "s", w.removesuffix("s"), w.removesuffix("es")} & plain)
    return sorted({w for w in re.findall(r"[A-Z][\w'’&-]+(?: [A-Z][\w'’&-]+)+", english)
                   if not _COMMON & set(w.split()) and not any(key(x) in there for x in w.split() if len(x) > 2)
                   and not all(common(x) for x in w.split())})[:20]


def side_by_side(a: Report, b: Report) -> list[dict]:
    """The same report in two languages, section by section: numbers, dates and names one has and the other does not.
    {"name", "a", "b" (titles), "page", "only_a", "only_b" (numbers), "names" (in the English one only)}"""
    pa, pb = parts(a), parts(b)
    if len(pa) < 3 or len(pb) < 3:             # no headings to go by: the whole text at once
        pa, pb = [Part(1, 0, "", a.text)], [Part(1, 0, "", b.text)]
    match = _pairs(pa, pb, a.ko, b.ko)
    out, english = [], (b if a.ko else a).text
    for i, p in enumerate(pa):
        if i not in match:
            if p.no:
                out.append({"name": p.name, "a": p.title, "b": None, "page": p.page, "only_a": [], "only_b": [], "names": []})
            continue
        q = pb[match[i]]
        only_a, only_b = apart(numbers(p.text, a.ko), numbers(q.text, b.ko))
        names = names_missing(*((p.text, q.text) if b.ko else (q.text, p.text)), english)
        out.append({"name": p.name, "a": p.title, "b": q.title if q.no == p.no or not q.no else f"{q.no}. {q.title}",
                    "page": q.page, "only_a": only_a, "only_b": only_b, "names": names})
    out += [{"name": q.name, "a": None, "b": q.title, "page": q.page, "only_a": [], "only_b": [], "names": []}
            for j, q in enumerate(pb) if q.no and j not in match.values()]
    return out
