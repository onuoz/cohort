"""The parts every page is built from: titles, cards, rows that open, stat strips, status words.

One place for the look, so a new page matches the others without a style of its own. The rules themselves are in
static/cohort.css; what widgets and tables draw by themselves is in .streamlit/config.toml.
"""
from __future__ import annotations

import html
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import streamlit as st

from i18n import lang

CSS = Path(__file__).parent / "static" / "cohort.css"
MAX_UPLOAD = 20                                # MB for one file; only a finished report may be bigger (finalview.MAX_MB)

# Words Streamlit writes itself and does not translate
KO_CSS = """
[data-testid="stFileUploaderDropzone"] button [data-testid="stMarkdownContainer"] p{font-size:0}
[data-testid="stFileUploaderDropzone"] button [data-testid="stMarkdownContainer"] p::after{content:"파일 선택";font-size:14px}
[data-testid="stFileUploaderDropzoneInstructions"] span{font-size:0}
[data-testid="stFileUploaderDropzoneInstructions"] span::after{content:"끌어다 놓아도 돼요 · 20MB까지";font-size:13px}
[class*="st-key-fr_ck_"] [data-testid="stFileUploaderDropzoneInstructions"] span::after{content:"끌어다 놓아도 돼요 · 100MB까지"}
"""
# What its "Is Streamlit still running?" box says here instead (static/cohort.css makes it a small note)
LOST = {"ko": "인터넷 연결이 끊겼어요. 다시 연결하는 중이에요.", "en": "The connection is lost. Trying again."}


# On a phone the list of pages lies over the page it opens: it closes by itself after a choice
MENU_JS = """<script>if (!window.cohortMenu) { window.cohortMenu = true; document.addEventListener("click", (e) => {
  const link = e.target.closest && e.target.closest('[data-testid="stSidebarNavLink"]');
  const shut = document.querySelector('[data-testid="stSidebarCollapseButton"] button');
  if (link && shut) setTimeout(() => shut.click(), 80); }); }</script>"""

# While someone only looks: what needs the edit mode is not there (its key starts with ed_, or it is a button that is
# switched off), and the fields read as text
VIEW_CSS = """
[data-testid="stLayoutWrapper"]:has(>[class*="st-key-ed_"]),[class*="st-key-ed_"],[class*="st-key-quiet_ed_"],
[data-testid="stLayoutWrapper"]:has(>.st-key-card_gm),
[data-testid="stElementContainer"]:has([data-testid="stButton"] button:disabled),
[data-testid="stColumn"]:has(+[data-testid="stColumn"] [class*="st-key-paper_"]){display:none !important}
:is([data-testid="stTextInputRootElement"],[data-testid="stNumberInputContainer"]) input:disabled,
[data-testid="stTextAreaRootElement"] textarea:disabled,[data-testid="stDateInputField"][data-disabled] *,
[data-testid="stCheckbox"][data-disabled] p,[data-testid="stSelectbox"] [data-disabled] :is(input,span,div){color:var(--ink);-webkit-text-fill-color:var(--ink);opacity:1;cursor:default}
:is(input,textarea):disabled::placeholder{color:transparent;-webkit-text-fill-color:transparent}
:is([data-testid="stNumberInputContainer"],[data-testid="stDateInput"],[data-testid="stSelectbox"]) button:disabled{display:none}
"""


def esc(v) -> str:
    return html.escape("" if v is None else str(v))


def distinct(names: dict) -> dict:
    """id -> name for a picker, with a number after a name that was used before: a picker finds a choice by its text."""
    seen, out = {}, {}
    for k, n in names.items():
        seen[n] = seen.get(n, 0) + 1
        out[k] = n if seen[n] == 1 else f"{n} ({seen[n]})"
    return out


def style() -> None:
    """The shared look; call once per run, before anything is drawn."""
    st.html(f"<style>{CSS.read_text(encoding='utf-8')}{KO_CSS if lang() == 'ko' else ''}"
            f":root{{--lost:\"{LOST['ko' if lang() == 'ko' else 'en']}\"}}</style>")


def view_style() -> None:
    """On top of style(), for the runs of someone who only looks."""
    st.html(f"<style>{VIEW_CSS}</style>")


def title(text: str, note: str = "", where=None) -> None:
    (where or st).html(f'<h1 class="u-title">{esc(text)}</h1>' + (f'<p class="u-sub">{esc(note)}</p>' if note else ""))


def section(text: str, note: str = "", count=None, where=None) -> None:
    """The title above a card or a list."""
    n = "" if count is None else f"<small>{esc(count)}</small>"
    (where or st).html(f'<h2 class="u-sec">{esc(text)}{n}</h2>' + (f'<p class="u-note">{esc(note)}</p>' if note else ""))


def head(text: str, note: str = "", where=None) -> None:
    """The title inside a card."""
    (where or st).html(f'<h3 class="u-head">{esc(text)}</h3>' + (f'<p class="u-note">{esc(note)}</p>' if note else ""))


def card(key: str, where=None, **kw):
    """A white card. `key` is unique on the page; the other options are those of st.container."""
    return (where or st).container(key=f"card_{key}", **kw)


def rows(key: str, where=None):
    """A white list whose rows are drawn with tap()."""
    return (where or st).container(key=f"list_{key}", gap=None)


def tap(key: str, body: str, label: str, on_click, args=(), where=None):
    """A row or card that opens something wherever it is pressed: `body` is what it shows, `label` is what a
    screen reader says. Returns the container, for a button of its own on top (key it `act_...`)."""
    box = (where or st).container(key=f"tap_{key}", gap=None)
    box.html(body)
    box.button(label, key=f"tapb_{key}", on_click=on_click, args=args, width="stretch")
    return box


def row(text: str, note: str = "", right: str = "", left: str = "", chevron: bool = True, wide: bool = False,
        act: bool = False) -> str:
    """The inside of a list row. `right` and `left` are HTML; `text` and `note` are plain text. wide: the note sits on
    the right when there is room, instead of below. act: leaves room for a button at the end."""
    cls = "u-row" + (" wide" if wide else "") + (" has-act" if act else "")
    return (f'<div class="{cls}">{left}<div class="grow"><div class="t">{esc(text)}</div>'
            + (f'<div class="d">{esc(note)}</div>' if note else "") + "</div>"
            + (f'<div class="r">{right}</div>' if right else "") + ('<i class="chev"></i>' if chevron else "") + "</div>")


def picks(key: str, n: int, where=None):
    """A white list to pick from, beside what is open; it scrolls by itself once it is longer than the screen."""
    return (where or st).container(key=f"picks_{key}", height=min(760, 18 + 60 * n), gap=None, border=False)


def pick_row(text: str, note: str = "", small: str = "", left: str = "", right: str = "", on: bool = False,
             num: int | None = None, slim: bool = False, of: int = 0) -> str:
    """The inside of a row in picks(). `left` and `right` are HTML, the rest is plain text; on: this one is open; slim: one
    line, for a long list under headings; num: its number, of: how many there are, so every row leaves the same room."""
    no = "" if num is None else f'<span class="num{" long" if of > 99 else ""}">{num}</span>'
    return (f'<div class="u-row pick{" slim" if slim else ""}{" on" if on else ""}">{no}'
            + f'{left}<div class="grow"><div class="t">{esc(text)}' + (f"<small>{esc(small)}</small>" if small else "") + "</div>"
            + (f'<div class="d">{esc(note)}</div>' if note else "") + "</div>"
            + (f'<div class="r">{right}</div>' if right else "") + "</div>")


def picked(key: str, ids: list):
    """The open row of a list: the one pressed last or, once that has left the list, the one now in its place."""
    s = st.session_state
    cur = s.get(key)
    if cur not in ids:
        cur = ids[min(s.get(f"_{key}_at", 0), len(ids) - 1)]
        s[key] = cur
    s[f"_{key}_at"] = ids.index(cur)
    return cur


_LEGAL = {"co", "ltd", "inc", "corp", "llc", "corporation", "company", "주식회사", "주", "㈜"}


def initials(name: str, two: bool = False) -> str:
    words = [w for w in re.split(r"[\s\-_.,()]+", str(name or "")) if w and w.lower() not in _LEGAL]
    if two and len(words) > 1 and all(ord(w[0]) < 128 for w in words[:2]):
        return (words[0][0] + words[1][0]).upper()
    return (words[0][:1] if words else "?").upper()


def avatar(name: str, photo: str = "", logo: str = "", big: bool = False, company: bool = False) -> str:
    """A photo, a logo on white, or the initials on grey: round for a person, one same box for every company."""
    size = (" co" if company else "") + (" big" if big else "")
    if photo or logo:
        kind = "" if photo else " logo"
        return (f'<div class="u-ava{kind}{size}" role="img" aria-label="{esc(name)}" '
                f'style="background-image:url({photo or logo})"></div>')
    return f'<div class="u-ava{size}">{esc(initials(name, big))}</div>'


def dot(text: str, tone: str = "") -> str:
    """A status: a small coloured dot and the word. tone: blue, green, orange, red or nothing for grey."""
    return f'<span class="u-dot {tone}">{esc(text)}</span>'


def meter(share: float) -> str:
    return f'<span class="u-meter"><i style="width:{max(0.0, min(1.0, share)) * 100:.1f}%"></i></span>'


def facts(items, where=None) -> None:
    """What is known, one line each: the name in grey, then the value."""
    (where or st).html('<div class="u-kv">' + "".join(f'<div class="k">{esc(k)}</div><div class="v">{esc(v)}</div>'
                                                     for k, v in items) + "</div>")


def stats(items, where=None) -> None:
    """Numbers side by side in one card: (label, value) or (label, value, note)."""
    cells = "".join(f"<div><span>{esc(i[0])}</span><b{' class=\"long\"' if len(str(i[1])) > 12 else ''}>{esc(i[1])}</b>" + (f"<i>{esc(i[2])}</i>" if len(i) > 2 and i[2] else "")
                    + "</div>" for i in items)
    (where or st).html(f'<div class="u-stats">{cells}</div>')


def empty(text: str, note: str = "", where=None) -> None:
    (where or st).html(f'<div class="u-empty"><b>{esc(text)}</b>{esc(note)}</div>')


def tz() -> ZoneInfo:
    """The viewer's time zone (their browser tells it), or Seoul."""
    try:
        return ZoneInfo(st.context.timezone or "Asia/Seoul")
    except Exception:  # noqa: BLE001
        return ZoneInfo("Asia/Seoul")


def when(ts: float) -> str:
    """A moment the way a phone writes it: the time today, the date before that."""
    t = datetime.fromtimestamp(ts, tz())
    if t.date() == datetime.now(tz()).date():
        return f"{t:%H:%M}"
    return f"{t.month}. {t.day}. {t:%H:%M}" if lang() == "ko" else f"{t.day} {t:%b %H:%M}"
