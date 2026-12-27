"""The final report on screen, in the order one is really finished: settle, write, check, hand in.

finalreport.py holds what the report says and how it is laid out, reportcheck.py what a finished file is held to; this file
only draws them. programs.py opens it from the Reports tab.
"""
from __future__ import annotations

import copy
import hashlib
import io
import os
import re
import tempfile
import time
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

import ai
import docgen
import finalreport as fr
import reportcheck as rc
import ui
from i18n import lang

PACK = components.declare_component("cohort_pack", path=str(Path(__file__).parent / "pack"))
MAX_MB = 100                                   # a finished report with its photos; the rest of the app takes 20

STR = {
    "settle": ("Settle", "정하기"), "write": ("Write", "쓰기"), "check": ("Check", "점검"), "pack": ("Hand in", "묶기"),
    # settle
    "s_cap": ("Settle these first and the report needs far fewer versions. They hold everywhere in it.",
              "여기부터 정해 두면 버전이 늘지 않아요. 정한 내용은 보고서 전체에 똑같이 들어가요."),
    "layout": ("Layout", "보고서 틀"), "full": ("Government final report", "정부 최종보고서"), "simple": ("Short version", "간단형"),
    "full_d": ("Chapters, tables and wording of a final report that was really submitted.",
               "실제로 제출한 최종보고서의 장과 표, 문체를 그대로 써요."),
    "simple_d": ("Seven short sections, from the overview to next steps.", "사업 개요부터 향후 계획까지 짧게 써요."),
    "cover": ("Cover", "표지"), "doc_name": ("Document name", "문서 이름"), "doc_ph": ("Final Report", "최종보고서"),
    "asof": ("As of", "기준일"), "letter": ("Add a letter of submission", "제출문 넣기"),
    "words": ("Names and words", "이름과 말"),
    "words_cap": ("Startups are written as in Companies. Only list a name to write differently, or a word to keep to one form. "
                  "Text and files follow by themselves.",
                  "참가사는 회사 정보에 있는 이름으로 써요. 다르게 쓸 이름이나 하나로 맞출 말만 적어 주세요. 글과 파일이 알아서 따라가요."),
    "w_ok": ("Write", "쓸 표기"), "w_alt": ("Instead of (commas between)", "바꿀 표기 (쉼표로 여러 개)"),
    "goals": ("Meetings per startup", "기업당 미팅 목표"),
    "goals_cap": ("The rate then counts the startups that reached the goal.", "정하면 목표를 채운 기업 수로 달성률을 세요."),
    "g_inv": ("With investors", "투자자"), "g_biz": ("With corporates and agencies", "기업·기관"),
    "outline": ("Sections", "넣을 절"), "outline_cap": ("Switch off what this report does not need; numbers and references follow.",
                                                     "필요 없는 절은 끄고 제목은 고쳐 쓰세요. 번호와 참조는 알아서 맞춰져요."),
    "o_on": ("In", "넣기"), "o_ch": ("Chapter", "장"), "o_title": ("Title", "절 제목"),
    "annexes": ("Attachments", "별첨"), "annexes_cap": ("The text calls them by number, in this order. Each goes in as a file of its own.",
                                                     "이 순서대로 번호가 붙고 본문이 그 번호로 불러요. 별첨은 하나씩 따로 파일로 내요."),
    "a_no": ("No", "번호"), "a_title": ("Title", "별첨 이름"), "a_get": ("Files the app can make", "앱에서 바로 받을 수 있는 별첨"),
    "master": ("The version to follow", "기준본"),
    "master_cap": ("With a Korean and an English report, name the file that decides when they differ. Start matching once it is final.",
                   "한글본과 영어본을 같이 낼 때 어느 파일을 따를지 적어 두세요. 기준본이 확정된 뒤에 맞추기 시작해야 두 번 일하지 않아요."),
    "m_name": ("File name", "파일 이름"), "m_date": ("Date", "날짜"),
    # write
    "w_title": ("Text", "내용"), "w_left": ("{n} places to fill in", "쓸 곳 {n}개 남았어요"), "w_none": ("Nothing left to fill in", "빈 곳 없이 다 썼어요"),
    "w_cap": ("Filled in from the program first. A line with ✎ is for you to write.", "프로그램 자료로 먼저 채웠어요. ✎가 있는 줄만 직접 쓰면 돼요."),
    "rules": ("How to write it", "쓰는 법"), "refill": ("Refill from the program", "자료로 다시 채우기"),
    "refill_all": ("Refill every section", "모든 절 다시 채우기"), "refill_ok": ("Yes, replace what was typed", "직접 쓴 글도 지우고 다시 채울게요"),
    "counts": ("Numbers by startup", "기업별 숫자"),
    "counts_cap": ("Typed once here; the table, the totals and the KPIs all use them.", "여기에 한 번만 적으면 본문 표와 합계, KPI가 모두 같은 숫자를 써요."),
    "c_startup": ("Startup", "기업"),
    "src": ("Compare with the other version", "기준본과 맞춰 보기"),
    "src_cap": ("Paste this section from the other version (English or Korean) to see which numbers and names differ.",
                "기준본에서 이 절만 복사해 붙이면 숫자와 이름이 다른 곳을 찾아요. 영어본과 한글본도 견줄 수 있어요."),
    "src_ph": ("Paste the section here", "이 절의 글을 붙여넣어 주세요"), "src_same": ("Numbers and names are the same.", "숫자와 이름이 모두 같아요."),
    "only_src": ("Only in the pasted text", "붙여넣은 글에만 있어요"), "only_here": ("Only in this section", "이 절에만 있어요"),
    "no_name": ("Names not in this section", "이 절에 없는 이름"), "src_ai": ("Write this section from it", "이 글을 따라 AI로 쓰기"),
    "pics": ("Photos", "사진 넣기"),
    "pics_cap": ("Up to four for each event, cut to one size. They go into the file you download and are not kept in the app.",
                 "행사마다 네 장까지, 같은 크기로 맞춰 넣어요. 받는 파일에만 들어가고 앱에는 저장하지 않아요."),
    "pics_of": ("Event", "행사"), "pics_up": ("Photos of {x}", "{x} 사진"), "pics_n": ("{n} added", "{n}장 넣음"), "pics_clear": ("Remove these photos", "이 사진 빼기"),
    "pics_text": ("Captions (one line for each photo)", "사진 설명 (한 줄에 하나씩)"),
    "get": ("Hangul file (.hwpx)", "한글 파일 받기"), "preview": ("Preview pages", "쪽 미리보기"),
    "get_note": ("The contents already have page numbers. Finish in Hangul, then bring the file to Check.",
                 "목차 쪽번호까지 채워서 드려요. 한글에서 마무리한 뒤 '점검'에 올려 주세요."),
    # check
    "k_cap": ("Bring the finished file, .hwpx or PDF. Page numbers, cut tables, totals, dates and names are checked in one go. "
              "The file is not kept.", "마무리한 한글 파일(.hwpx)이나 PDF를 올려 주세요. 목차 쪽번호, 잘리는 표, 합계, 요일, 이름까지 한 번에 확인해요. 파일은 저장하지 않아요."),
    "k_file": ("Finished file", "완성본"), "k_other": ("Compare with (optional)", "견줄 파일 (없어도 돼요)"),
    "k_other_cap": ("An older version shows what changed. The other language shows numbers and names that differ.",
                    "이전 버전을 올리면 바뀐 곳을, 영어본을 올리면 숫자와 이름이 다른 곳을 보여 드려요."),
    "k_wait": ("Reading the file…", "파일을 읽고 있어요…"), "k_fixing": ("Repairing…", "고치고 있어요…"),
    "k_type": ("Only .hwpx and PDF files can be checked. Save an old .hwp as .hwpx in Hangul.", ".hwpx와 PDF만 확인할 수 있어요. 옛 .hwp는 한글에서 .hwpx로 저장해 주세요."),
    "k_open": ("The file could not be opened. If it has a password, remove it and try again.", "파일을 열지 못했어요. 암호가 걸려 있으면 풀고 다시 올려 주세요."),
    "k_big": ("This file is too big to read here.", "파일이 너무 커서 여기서는 읽을 수 없어요."),
    "k_scan": ("This PDF is made of pictures, so there is no text to check.", "글자가 그림으로 된 PDF라 읽을 수 없어요. 한글에서 바로 저장한 PDF를 올려 주세요."),
    "k_pages": ("Pages", "쪽"), "k_fix": ("To fix", "고칠 것"), "k_look": ("To look at", "확인할 것"), "k_ok": ("Fine", "이상 없음"),
    "k_fine": ("Nothing to fix. Ready to hand in.", "고칠 것이 없어요. 이대로 내도 돼요."),
    "k_oklist": ("Checked and fine", "확인했고 이상 없어요"), "k_more": ("and {n} more", "그 밖에 {n}곳"), "k_p": ("p. {n}", "{n}쪽"),
    "f_title": ("Repair it here", "여기서 고치기"),
    "f_cap": ("These need no one to decide. Everything else in the file stays as it is.", "사람이 정하지 않아도 되는 것만 고쳐요. 나머지 글과 모양은 그대로 둬요."),
    "f_toc": ("Contents page numbers", "목차 쪽번호"), "f_tables": ("Tables cut at a page end", "잘리는 표"), "f_words": ("Names and words", "정한 표기"),
    "f_pics": ("Heavy photos", "무거운 사진"), "f_go": ("Repair", "고치기"), "f_get": ("Download the repaired file", "고친 파일 받기"),
    "f_done": ("Repaired: {x}.", "고쳤어요. {x}"), "f_none": ("There was nothing left to repair.", "고칠 곳이 남아 있지 않았어요."),
    "n_toc": ("{n} contents lines", "목차 {n}줄"), "n_tables": ("{n} tables", "표 {n}개"), "n_words": ("{n} names and words", "표기 {n}곳"),
    "n_pictures": ("{n} photos ({a} MB to {b} MB)", "사진 {n}장 ({a}MB에서 {b}MB로)"),
    "d_title": ("What changed", "바뀐 곳"), "d_none": ("The text is the same.", "글은 똑같아요."),
    "d_edit": ("{n} changed", "고친 줄 {n}"), "d_new": ("{n} new", "새로 들어간 줄 {n}"), "d_gone": ("{n} gone", "빠진 줄 {n}"),
    "x_title": ("Side by side", "나란히 견주기"), "x_none": ("Numbers and names agree in every section.", "모든 절에서 숫자와 이름이 같아요."),
    "x_cap": ("Section by section. A number listed under one file is missing from the other.", "절마다 견줬어요. 한쪽에만 있는 숫자와 이름이에요."),
    "x_a": ("Only in {f}", "{f}에만"), "x_en": ("the English file", "영어본"), "x_ko": ("the Korean file", "한글본"), "x_b": ("the other file", "견준 파일"),
    "x_this": ("this file", "완성본"), "x_miss": ("This section is only in {f}.", "{f}에만 있는 절이에요."),
    # pack
    "p_cap": ("Put the report and its attachments in one zip. It is made in this browser, so nothing is uploaded, and the names stay "
              "readable on Windows.", "본문과 별첨을 zip 하나로 묶어요. 파일은 올라가지 않고 이 브라우저 안에서만 묶이고, 윈도우에서도 한글 이름이 깨지지 않아요."),
}

CHECKS = {  # code: (title en, ko), (what it means en, ko)
    "left": (("Places not written yet", "아직 쓸 곳"), ("✎, TBD or a note to fill in later is still there.", "✎, '작성 필요', TBD 같은 표시가 남아 있어요.")),
    "toc": (("Contents page numbers", "목차 쪽번호"), ("The contents name another page than the heading is on.", "목차에 적힌 쪽과 실제 쪽이 달라요.")),
    "toc_lost": (("Contents lines without a heading", "본문에서 못 찾은 목차 줄"),
                 ("The title may be worded differently in the text.", "목차와 본문에 제목이 서로 다르게 적혀 있을 수 있어요.")),
    "toc_miss": (("Sections missing from the contents", "목차에 없는 절"), ("They are in the text only.", "본문에는 있는데 목차에 빠져 있어요.")),
    "pages": (("Page count", "쪽수"), ("A cell merged over many rows is taller than a page, so pages could not be counted. Save the file as a PDF in "
                                     "Hangul and check that.", "여러 행을 합친 칸이 한 쪽보다 길어서 쪽을 셀 수 없었어요. 한글에서 PDF로 저장해 올리면 확인돼요.")),
    "cut": (("Tables cut at a page end", "쪽 끝에서 잘리는 표"), ("A row is cut through its middle, or the lower part is not printed.",
                                                          "행 가운데가 잘리거나 아래쪽이 인쇄되지 않아요.")),
    "sums": (("Totals", "표의 합계"), ("Added up again, these come out differently.", "다시 더해 보니 다르게 나와요.")),
    "numbers": (("Section numbers", "절 번호"), ("A number comes twice or is skipped.", "번호가 겹치거나 건너뛰었어요.")),
    "words": (("Names and words", "정한 표기"), ("Written differently from what you settled.", "'정하기'에서 정한 표기와 다르게 적혀 있어요.")),
    "annexes": (("Attachment numbers", "별첨 번호"), ("The numbers in the text and the list of attachments do not match.", "본문이 부르는 번호와 별첨 목록이 안 맞아요.")),
    "days": (("Days of the week", "요일"), ("The day does not match the date.", "날짜와 요일이 안 맞아요.")),
    "ids": (("Personal numbers", "개인번호"), ("They look like ID or passport numbers. Hide them before the file goes out. Numbers inside pictures cannot be read.",
                                          "주민등록번호나 여권번호처럼 보여요. 내기 전에 가려 주세요. 사진 속 번호는 읽지 못해요.")),
    "marks": (("Highlights and tracked changes", "형광펜과 변경 기록"), ("Left over from editing.", "고치면서 남은 표시예요.")),
    "glued": (("Bullets run together", "붙어 버린 글머리표"), ("Two points are in one paragraph.", "글머리표 두 개가 한 문단에 들어 있어요.")),
    "blank": (("Empty pages", "빈 쪽"), ("Nothing is printed on them.", "아무것도 없는 쪽이에요.")),
    "variants": (("One name, two spellings", "같은 이름, 다른 표기"), ("Choose one and add it to Names and words; it can then be changed everywhere at once.",
                                                              "하나로 골라 '정하기'의 이름과 말에 적으면 한 번에 바꿀 수 있어요.")),
    "particles": (("Particles", "조사"), ("They do not fit the word before them.", "앞말과 안 맞는 을·를, 이·가예요.")),
    "english": (("English sentences", "영어로 남은 문장"), ("In a Korean report. Fine if left on purpose.", "일부러 둔 것이 아니면 우리말로 옮겨 주세요.")),
    "colours": (("Text in colour", "검정이 아닌 글자"), ("Often left over from a draft.", "초안에서 남은 색일 수 있어요.")),
    "pictures": (("Photos", "사진 용량"), ("A heavy file is slow to open and hard to send.", "파일이 무거우면 여는 데 오래 걸리고 보내기 어려워요.")),
}
IDS = {"rrn": ("resident registration number", "주민등록번호"), "nric": ("NRIC or FIN", "싱가포르 신분번호"), "passport": ("passport number", "여권번호")}


def ss():
    return st.session_state


def T(key: str, **kw) -> str:
    s = STR[key][1 if lang() == "ko" else 0]
    return s.format(**kw) if kw else s


def L(pair) -> str:
    return pair[1 if lang() == "ko" else 0]


def P():
    import programs   # programs.py draws this module, so it is looked up when needed
    return programs


def plain_no(text: str) -> str:
    """Ⅲ-7 as III-7: on screen the one-character numerals come wide in some fonts. The file keeps them."""
    return text.translate({ord(c): x for c, x in zip(rc.ROMAN, rc.LATIN)})


# ---------------------------------------------------------------- the document
def layout(r: dict) -> str:
    """full or simple. A report saved before there was a choice keeps the short layout it was written in."""
    return r.get("layout") or ("simple" if any(k.startswith("g_") for k in r.get("sections") or {}) else "full")


def front_of(r: dict, d: dict) -> dict:
    """The cover as it will be printed: what was typed, and the program's own details where nothing was."""
    typed = r.get("front") or {}
    out = {**P().gov_front_defaults(d), **{k: v for k, v in typed.items() if v not in (None, "")}}
    out["doc_name"] = str(typed.get("doc_name") or "").strip() or (T("doc_ph") if layout(r) == "full" else P().T("rp_doc_final"))
    return out


def context(pid: str, d: dict, r: dict) -> dict:
    p = P()
    c = p.report_context(pid, d, "final", p.pdate(r.get("asof")) or p.today())
    by = {p.norm(p.API["dir_name"]("partner", x)): x.get("Type") for x in (p.API["dir_rows"]("partner") if p.API.get("dir_rows") else [])}
    types = c["matching"].get("types") or {}
    c.update(front=front_of(r, d), spend=r.get("spend") or {}, setup=r.get("setup") or {}, counts=r.get("counts") or {}, org=p.org_info(),
             partner_types={str(h).strip().lower(): types.get(h) or by.get(p.norm(h)) or "" for h in c["matching"].get("partners") or []})
    return c


def refresh(r: dict, x: fr.Data) -> list[str]:
    """Every section nobody has edited follows the program. Returns the ones whose text changed."""
    secs, auto, changed = r.setdefault("sections", {}), r.setdefault("auto", {}), []
    for ch in x.plan:
        for s in ch["sections"]:
            k, new = s["key"], fr.build(s["key"], x.c, x)
            if k not in secs or (secs[k] == auto.get(k) and new != auto[k]):
                secs[k] = auto[k] = new
                changed.append(k)
    return changed


def draw(pid: str, d: dict, g: int, bar) -> None:
    """`bar` is the row with the choice of document; the steps go at its other end."""
    p = P()
    default = {"kind": "final", "title": f"{d.get('name')} {p.T('rp_doc_final')}", "asof": p.today().isoformat(),
               "byline": f"{docgen.kdate(p.today())}  {d.get('pm') or 'Plug and Play'}", "sections": {}, "auto": {}, "layout": "full"}
    w = p.wc("rp_w", "report", f"{pid}:final", pid, default)
    r = w.data
    full = layout(r) == "full"
    x = None
    if full:   # what follows from the program is not a change worth saving: anyone who opens the report gets the same
        in_sync = p.h(r) == w.saved
        x = fr.Data(context(pid, d, r))
        moved = refresh(r, x)
        for k in moved:                        # only its own box starts over: a table being filled in keeps its place
            if p.wkey("rp_w", k) in ss():
                ss()[p.wkey("rp_w", k)] = r["sections"][k]
        if moved and in_sync:
            w.saved, w.loaded = p.h(r), copy.deepcopy(r)
    mem = ss().setdefault("fr_step", {})
    begun = not full or r.get("setup") or any(v != (r.get("auto") or {}).get(k) for k, v in r["sections"].items())
    step = bar.segmented_control("step", ("settle", "write", "check", "pack"), default=mem.get(pid, "write" if begun else "settle"),
                                 format_func=T, key=f"fr_step_{pid}_{lang()}", required=True, label_visibility="collapsed") or "write"
    mem[pid] = step
    if step == "settle":
        settle(pid, d, w, x)
    elif step == "check":
        check(pid, r, d)
    elif step == "pack":
        pack(pid, r, d)
    elif full:
        write(pid, d, w, x)
    else:
        p.sections_view(pid, d, "final")
        return
    w.save(r.get("title", ""))


# ---------------------------------------------------------------- 1. settle
def _id_rows(rows: list, prefix: str, g: int) -> list[dict]:
    p = P()
    return [{**r, "id": p._rid(r, prefix, g, i)} for i, r in enumerate(rows)]


def _cover_boxes(d: dict, w, where, full: bool) -> None:
    p, r = P(), w.data
    base = p.gov_front_defaults(d)
    for key, label in (("title", "gv_title"), ("to", "gv_to")):
        p.text_box("rp_w", where, p.T(label), f"front/{key}", placeholder=str(base.get(key) or ""))
    a, b = where.columns(2)
    p.text_box("rp_w", a, p.T("gv_org"), "front/org", placeholder=str(base.get("org") or ""))
    p.text_box("rp_w", b, p.T("gv_ceo"), "front/ceo", placeholder=str(base.get("ceo") or ""))
    a, b, c = where.columns(3)
    p.text_box("rp_w", a, T("doc_name"), "front/doc_name", placeholder=T("doc_ph") if full else p.T("rp_doc_final"))
    front = r.setdefault("front", {})
    v = b.date_input(p.T("gv_date"), value=p.pdate(front.get("date") or base.get("date")), key=p.wkey("rp_w", "f_date"))

    def keep_date(data: dict, v) -> None:
        if v and v.isoformat() != ((data.get("front") or {}).get("date") or base.get("date")):
            data.setdefault("front", {})["date"] = v.isoformat()
    keep_date(r, v)
    p.bind("rp_w", p.wkey("rp_w", "f_date"), keep_date)
    p.date_box("rp_w", c, T("asof"), "asof")
    row = where.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center")
    if full:
        front["letter"] = row.checkbox(T("letter"), value=bool(front.get("letter")), key=p.wkey("rp_w", "f_letter"))
    p.org_popover(row)
    if not front.get("letter"):
        front.pop("letter", None)
    if not front:
        r.pop("front")


def settle(pid: str, d: dict, w, x: fr.Data | None) -> None:
    p, r, full = P(), w.data, x is not None
    top = st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="bottom")
    ui.section(T("settle"), p.how(T("s_cap")), where=top.container())
    looking = not p.how("x")                   # someone who only looks gets the values, not the boxes
    v = layout(r) if looking else top.selectbox(T("layout"), ("full", "simple"), index=0 if full else 1, format_func=T,
                                                key=p.wkey("rp_w", "layout"), width=200, label_visibility="collapsed")
    if v != layout(r):
        r["layout"] = v
        w.save(r.get("title", ""))
        st.rerun()
    left, right = st.columns(2, gap="medium")
    with ui.card("fr_cover", left):
        ui.head(T("cover"), T("full_d" if full else "simple_d"))
        if looking:
            f = front_of(r, d)
            ui.facts([(k, v) for k, v in (
                (p.T("gv_title"), f.get("title")), (p.T("gv_to"), f.get("to")), (p.T("gv_org"), f.get("org")), (p.T("gv_ceo"), f.get("ceo")),
                (T("doc_name"), f["doc_name"]), (p.T("gv_date"), docgen.kdate(f["date"]) if f.get("date") else ""),
                (T("asof"), docgen.kdate(r["asof"]) if r.get("asof") else "")) if v])
        else:
            _cover_boxes(d, w, st, full)
    if not full:
        return
    setup = r.get("setup") or {}
    with ui.card("fr_words", right):
        ui.head(T("words"), p.how(T("words_cap")))
        g, lg = w.gen, lang()

        def rows_words(data: dict) -> list[dict]:
            s = data.get("setup") or {}
            return s["words"] if "words" in s else fr.default_words(lg)

        def keep_words(data: dict, recs: list[dict]) -> None:
            new = [{"id": y["id"], "ok": p.txt(y.get("ok")), "alt": p.txt(y.get("alt"))} for y in _id_rows(recs, "w", g) if p.txt(y.get("ok"))]
            if new != rows_words(data):
                data.setdefault("setup", {})["words"] = new
        p.table_box("rp_w", st, "words", rows_words, ["id", "ok", "alt"], keep_words, num_rows="dynamic", hide_index=True, width="stretch",
                    height=250, column_config={"id": None, "ok": st.column_config.TextColumn(T("w_ok"), width="medium"),
                                               "alt": st.column_config.TextColumn(T("w_alt"), width="large")})
    if not looking or setup.get("goal_inv") or setup.get("goal_biz"):
        with ui.card("fr_goals", right):
            ui.head(T("goals"), p.how(T("goals_cap")))
            for col, f in zip(st.columns(2), ("goal_inv", "goal_biz")):
                def keep_goal(data: dict, v, f=f) -> None:
                    if int(v or 0) != int(p.num((data.get("setup") or {}).get(f)) or 0):
                        data.setdefault("setup", {})[f] = int(v or 0)
                keep_goal(r, col.number_input(T("g_inv" if f == "goal_inv" else "g_biz"), min_value=0, step=1,
                                              value=int(p.num(setup.get(f)) or 0), key=p.wkey("rp_w", f)))
                p.bind("rp_w", p.wkey("rp_w", f), keep_goal)
    with ui.card("fr_outline", left):
        ui.head(T("outline"), p.how(T("outline_cap")))
        names = {**fr.CHAPTERS, **fr.CHAPTERS_FOR.get(x.tpl, {})}

        def rows_outline(data: dict) -> list[dict]:
            s = data.get("setup") or {}
            return [{"id": k, "on": fr.is_on(s, d, k), "chapter": L(names[v[0]][::-1]), "title": fr.title(s, d, k, lg)} for k, v in fr.SECTIONS.items()]

        def keep_outline(data: dict, recs: list[dict]) -> None:
            s = data.get("setup") or {}
            plain = {"use": {}, "titles": {}}
            use, titles = dict(s.get("use") or {}), dict(s.get("titles") or {})
            for y in recs:
                k = y.get("id")
                if k not in fr.SECTIONS:
                    continue
                if p.flag(y.get("on")) == fr.is_on(plain, d, k):
                    use.pop(k, None)
                else:
                    use[k] = p.flag(y.get("on"))
                t = p.txt(y.get("title"))
                if not t or t == fr.title(plain, d, k, lg):
                    titles.pop(k, None)
                else:
                    titles[k] = t
            for f, v in (("use", use), ("titles", titles)):
                if v != (s.get(f) or {}):
                    data.setdefault("setup", {})[f] = v
        p.table_box("rp_w", st, "outline", rows_outline, ["id", "on", "title", "chapter"], keep_outline, num_rows="fixed", hide_index=True,
                    width="stretch", height=420, column_config={
                        "id": None, "on": st.column_config.CheckboxColumn(T("o_on"), width=76),
                        "title": st.column_config.TextColumn(T("o_title"), width="medium"),
                        "chapter": st.column_config.TextColumn(T("o_ch"), disabled=True, width="medium")})
    with ui.card("fr_annexes", right):
        ui.head(T("annexes"), T("annexes_cap"))

        def rows_annex(data: dict) -> list[dict]:
            return [{**a, "no": i} for i, a in enumerate(fr.annexes(data.get("setup") or {}, x.tpl, lg), 1)]

        def keep_annex(data: dict, recs: list[dict]) -> None:
            new = [{"id": y["id"], "title": p.txt(y.get("title"))} for y in _id_rows(recs, "a", g) if p.txt(y.get("title"))]
            if new != fr.annexes(data.get("setup") or {}, x.tpl, lg):
                data.setdefault("setup", {})["annexes"] = new
        shown = p.table_box("rp_w", st, "annexes", rows_annex, ["id", "no", "title"], keep_annex, num_rows="dynamic", hide_index=True,
                            width="stretch", height="content", column_config={
                                "id": None, "no": st.column_config.NumberColumn(T("a_no"), disabled=True, width=60),
                                "title": st.column_config.TextColumn(T("a_title"), width="large")})
        numbered = [p.num(y.get("no")) for y in shown if p.txt(y.get("title"))]
        if numbered != list(range(1, len(numbered) + 1)):
            w.epochs["annexes"] = w.epochs.get("annexes", 0) + 1      # one was added or taken out: number them again
            w.save(r.get("title", ""))
            st.rerun()
        own = [(i, a) for i, a in enumerate(x.annexes, 1) if a.get("id") in fr.OWN_ANNEXES]
        made = [(i, a, fr.annex_markdown(a["id"], x)) for i, a in own]
        if any(md for _, _, md in made):
            st.caption(T("a_get"))
            bar = st.container(horizontal=True)
            for i, a, md in made:
                if md:
                    word = "별첨" if lg == "ko" else "Annex"
                    bar.download_button(f"{word} {i}. {a['title']}", lambda md=md: fr.annex_hwpx(md)[0], p.fname(f"{word} {i}. {a['title']}"),
                                        mime=p.HWPX_MIME, key=f"fr_annex_{a['id']}", on_click="ignore")
    if not looking or setup.get("master") or setup.get("master_date"):
        with ui.card("fr_master", left):
            ui.head(T("master"), p.how(T("master_cap")))
            a, b = st.columns([2, 1])
            p.text_box("rp_w", a, T("m_name"), "setup/master", placeholder="Final_Report_Eng.pdf")
            p.text_box("rp_w", b, T("m_date"), "setup/master_date", placeholder=docgen.kdate(p.today()))


# ---------------------------------------------------------------- 2. write
def cb_section(key: str) -> None:
    ss()["fr_sec"] = key


def _rules() -> None:
    st.html('<div class="u-kv">' + "".join(f'<div class="k">{ui.esc(a)}</div><div class="v">{ui.esc(b)}' + (
        f'<br><span class="u-note">{ui.esc(c)}</span>' if c else "") + "</div>" for a, b, c in fr.RULES[lang()]) + "</div>")


def _counts_box(r: dict, x: fr.Data, what: str) -> None:
    p, cols = P(), fr.COUNTS[what]
    startups = [(s["key"], s["name"]) for s in x.startups]

    def rows_of(data: dict) -> list[dict]:
        v = (data.get("counts") or {}).get(what) or {}
        return [{"id": k, "name": n, **{c[0]: (p.num_text if c[0] in fr.MONEY else lambda x: x)((v.get(k) or {}).get(c[0])) for c in cols}}
                for k, n in startups]

    def to_doc(data: dict, recs: list[dict]) -> None:
        old = (data.get("counts") or {}).get(what) or {}
        new = {}
        for y in recs:
            v = {c[0]: (p.txt if c[0] in fr.TYPED else p.amount)(y.get(c[0])) for c in cols}
            v = {a: b for a, b in v.items() if b not in (None, "")}
            if y.get("id") and v:
                new[y["id"]] = v
        new = {**{k: v for k, v in old.items() if k not in dict(startups)}, **new}   # a startup that left keeps its numbers
        if new != old:
            data.setdefault("counts", {})[what] = new
    fresh = ss().setdefault("fr_counts_open", {}).setdefault((ss()["rp_w"].id, what), not (r.get("counts") or {}).get(what))
    with st.expander(T("counts"), expanded=fresh, key=f"ed_fr_counts_{what}"):   # settled once: it must not fold while someone types
        st.caption(T("counts_cap"))
        def column(c: tuple):
            label, unit = re.fullmatch(r"([^()]+?)\s*(?:\((.+)\))?", L(c[1:][::-1])).groups()   # 상담액(USD): the unit waits in the tooltip
            if c[0] in fr.TYPED:
                return st.column_config.TextColumn(label, width=150 if c[0] == "item" else "medium")
            if c[0] in fr.MONEY:
                return p.amount_col(label, width=94, help=unit)
            return st.column_config.NumberColumn(label, min_value=0, width=94, help=unit)
        recs = p.table_box("rp_w", st, f"counts_{what}", rows_of, ["id", "name"] + [c[0] for c in cols], to_doc, num_rows="fixed",
                           hide_index=True, width="stretch", height=min(420, 40 + 35 * max(1, len(startups))), column_config={
                               "id": None, "name": st.column_config.TextColumn(T("c_startup"), disabled=True, width=150),
                               **{c[0]: column(c) for c in cols}})
        p.unread(recs, *[c[0] for c in cols if c[0] in fr.MONEY])


def _shown(text: str) -> str:
    """A section for the screen: small headings bold, no date taken for a numbered list and no dollar sign for a formula."""
    t = re.sub(r"(?m)^(□.+)$", r"\n**\1**\n", text).replace("<br>", " · ").replace("$", "\\$")
    return re.sub(r"(?m)^(\s*(?:[-*]\s+)?\d{1,4})\.(?=\s?\d)", r"\1\\.", t) or " "


def _smaller(data: bytes) -> bytes | None:
    from PIL import Image, ImageOps
    try:
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    except Exception:  # noqa: BLE001 - not a picture
        return None
    im = ImageOps.fit(im, (1280, 750))
    o = io.BytesIO()
    im.save(o, "JPEG", quality=84)
    return o.getvalue()


def _photos_box(pid: str, key: str, text: str, title: str) -> None:
    """Photos for a section's photo tables, with a line for each caption."""
    blocks = dict(fr.photo_blocks(text))
    if not blocks:
        return
    kept = ss().setdefault("fr_pics", {}).setdefault(pid, {})
    total = sum(len(kept.get((key, b), [])) for b in blocks)
    with st.expander(T("pics") + (f" · {T('pics_n', n=total)}" if total else ""), key=f"ed_fr_pics_{key}"):
        st.caption(T("pics_cap"))
        block = next(iter(blocks))
        if len(blocks) > 1:
            block = st.selectbox(T("pics_of"), list(blocks), format_func=lambda b: b or title, key=f"fr_pic_of_{key}", label_visibility="collapsed")
        at, turn = (key, block), ss().setdefault("fr_pic_turn", {})
        tail = f"{pid}_{key}_{hashlib.md5(block.encode()).hexdigest()[:8]}_{turn.get((pid, *at), 0)}"
        up = st.file_uploader(T("pics_up", x=block or title), type=["jpg", "jpeg", "png", "webp"], accept_multiple_files=True,
                              key=f"fr_pic_up_{tail}", label_visibility="collapsed", max_upload_size=ui.MAX_UPLOAD)
        ids = [f.file_id for f in (up or [])[:blocks[block]]]
        if ids and ids != [f for _, _, f in kept.get(at, [])]:
            said = {f: c for _, c, f in kept.get(at, [])}
            kept[at] = [(b, said.get(f.file_id, ""), f.file_id) for f in up[:len(ids)] if (b := _smaller(f.getvalue()))]
        if not kept.get(at):
            return
        st.image([b for b, _, _ in kept[at]], width=150)
        lines = st.text_area(T("pics_text"), "\n".join(c for _, c, _ in kept[at]).rstrip("\n"), key=f"fr_pic_say_{tail}", height=110).split("\n")
        kept[at] = [(b, lines[i].strip() if i < len(lines) else "", f) for i, (b, _, f) in enumerate(kept[at])]

        def cb_clear() -> None:
            kept.pop(at, None)
            turn[(pid, *at)] = turn.get((pid, *at), 0) + 1
        st.button(T("pics_clear"), key=f"fr_pic_no_{tail}", type="tertiary", on_click=cb_clear)


def _source_box(pid: str, r: dict, key: str, title: str, x: fr.Data, w) -> None:
    """The same section of the other version, pasted: what differs, without anyone reading the two line by line."""
    with st.popover(T("src"), type="tertiary", key=f"ed_fr_src_{key}", width="content"):
        st.caption(T("src_cap"))
        text = st.text_area(T("src"), key=f"fr_src_{pid}_{key}", height=180, placeholder=T("src_ph"), label_visibility="collapsed")
        if not text.strip():
            return
        here = fr.rewrite(r["sections"].get(key) or "", x.words)
        a_ko, b_ko = rc.korean(text), rc.korean(here)
        only_a, only_b = rc.apart(rc.numbers(text, a_ko), rc.numbers(here, b_ko))
        names = rc.names_missing(text, here) if not a_ko else rc.names_missing(here, text) if not b_ko else []
        rows = [(T("only_src"), only_a), (T("only_here"), only_b), (T("no_name"), names)]
        if any(v for _, v in rows):
            ui.facts([(k, " / ".join(v)) for k, v in rows if v])
        else:
            st.html(ui.dot(T("src_same"), "green"))
        if ai.available() and st.button(T("src_ai"), key=f"ed_fr_srcai_{key}", type="primary"):
            _ai(r, key, title, x, w, text)


def _ai(r: dict, key: str, title: str, x: fr.Data, w, source: str = "") -> None:
    p = P()
    try:
        with st.spinner(p.T("rp_ai_wait")):
            r["sections"][key] = ai.draft_final(title, fr.guide(key, x.lang), fr.build(key, x.c, x), r["sections"].get(key, ""), source,
                                                [f"{a}: {b}" + (f" ({c})" if c else "") for a, b, c in fr.RULES[x.lang]],
                                                [f"{ok} ({', '.join(alt)})" if alt else ok for ok, alt in x.words], x.lang)
            r.setdefault("auto", {}).pop(key, None)
        w.rebase()
        w.save(r.get("title", ""))
        st.rerun()
    except Exception as e:  # noqa: BLE001
        st.error(p.T("ai_fail", e=e))


def cb_refill(key: str | None) -> None:
    """One section, or every one, starts again from the program."""
    w = ss().get("rp_w")
    if w and w.data is not None:
        for k in [key] if key else list(w.data.get("sections") or {}):
            w.data["sections"].pop(k, None)
            (w.data.get("auto") or {}).pop(k, None)
        w.rebase()


def _file_button(pid: str, r: dict, d: dict, bar, look: str = "secondary"):
    """The report as a file, made when the button is pressed. Returns what makes it."""
    p = P()
    now = {"sections": dict(r["sections"]), "setup": dict(r.get("setup") or {}), "front": front_of(r, d), "lang": lang(), "program": d}
    pics = {k: [(b, c) for b, c, _ in v] for k, v in (ss().get("fr_pics") or {}).get(pid, {}).items()}

    def build() -> tuple[bytes, list[str]]:
        return fr.to_hwpx(now["sections"], now["setup"], now["program"], now["front"], now["lang"], pics)
    name = now["front"]["doc_name"] + (f"_{d.get('name')}" if d.get("name") else "")
    bar.download_button(T("get"), lambda: build()[0], p.fname(name), mime=p.HWPX_MIME, key="fr_get", type=look, on_click="ignore",
                        help=T("get_note"))
    return build


def _head(pid: str, r: dict, d: dict, title: str, cap: str) -> None:
    """The heading of a step that works on the finished file, with the file within reach."""
    top = st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="bottom")
    ui.section(title, cap, where=top.container())
    if layout(r) == "full":
        _file_button(pid, r, d, top)


def write(pid: str, d: dict, w, x: fr.Data) -> None:
    p, r = P(), w.data
    secs = r["sections"]
    flat = [(ch, s) for ch in x.plan for s in ch["sections"]]
    if not flat:
        ui.empty(T("outline"), T("outline_cap"))
        return
    waiting = {s["key"]: fr.left(secs.get(s["key"])) for _, s in flat}
    total = sum(waiting.values())
    top = st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="bottom")
    ui.section(T("w_title"), T("w_cap"), T("w_left", n=total) if total else T("w_none"), where=top.container())
    bar = top.container(horizontal=True, vertical_alignment="center", width="content")   # filled in once the text below is read
    keys = [s["key"] for _, s in flat]
    cur = ui.picked("fr_sec", keys)
    left, right = st.columns([4, 8], gap="medium")
    with ui.picks("fr", 13, left):
        last = None
        for ch, s in flat:
            if ch["no"] != last:
                last = ch["no"]
                st.html(f'<div class="u-cap">{rc.LATIN[ch["no"] - 1]}. {ui.esc(ch["title"])}</div>')
            n = waiting[s["key"]]
            body = ui.pick_row(s["title"], num=s["no"], on=s["key"] == cur, slim=True,
                               right=f'<span class="u-orange">{fr.MARK} {n}</span>' if n else '<i class="tick"></i>')
            ui.tap(f"fr_{s['key']}", body, s["title"], cb_section, (s["key"],))
    ch, s = next((ch, s) for ch, s in flat if s["key"] == cur)
    with ui.card("fr_open", right):
        ui.head(f"{rc.LATIN[ch['no'] - 1]}-{s['no']}. {s['title']}", fr.guide(cur, lang()))
        if cur in fr.COUNTS_IN:
            _counts_box(r, x, fr.COUNTS_IN[cur])
        if cur == "f_budget":
            with st.container(key="ed_fr_spend"):
                p.spend_box(d)
        tools = st.container(horizontal=True, vertical_alignment="center", key="ed_fr_tools")
        tools.button(T("refill"), key=f"fr_refill_{cur}", type="tertiary", on_click=cb_refill, args=(cur,))
        if ai.available() and tools.button(p.T("rp_ai"), key=f"ed_fr_ai_{cur}", type="tertiary"):
            _ai(r, cur, s["title"], x, w)
        with tools:
            _source_box(pid, r, cur, s["title"], x, w)
        with st.container(key="ed_fr_text"):
            p.text_box("rp_w", st, s["title"], cur, area=True, height=300, label_visibility="collapsed")
        text = fr.rewrite(secs.get(cur) or "", x.words)
        with st.container(key="fr_paper"):     # how it reads, right under what is being typed
            st.markdown(_shown(text))
        _photos_box(pid, cur, text, s["title"])
    with bar.popover(T("rules"), key="fr_rules"):
        _rules()
    seen = bar.button(T("preview"), key="fr_preview")
    build = _file_button(pid, r, d, bar, "primary")
    with st.popover(T("refill_all"), type="tertiary", key="quiet_ed_fr_refill"):
        st.checkbox(T("refill_ok"), key="fr_refill_ok")
        st.button(T("refill_all"), key="ed_fr_refill_go", on_click=cb_refill, args=(None,), disabled=not ss().get("fr_refill_ok"))
    if seen:
        try:
            with st.spinner(T("k_wait")):
                data, issues = build()
                ss()["fr_pv"] = (w.id, p.h(r), docgen.preview_html(data), issues)
        except Exception as e:  # noqa: BLE001
            st.error(p.T("rp_issues", e=e))
    pv = ss().get("fr_pv")
    if pv and pv[0] == w.id:
        if pv[3]:
            st.warning(p.T("rp_issues", e="; ".join(pv[3])))
        if pv[1] != p.h(r):
            st.caption(p.T("rp_pv_old"))
        with st.expander(p.T("rp_preview"), expanded=True):
            components.html(pv[2], height=900, scrolling=True)


# ---------------------------------------------------------------- 3. check
def _read(up) -> rc.Report:
    return rc.Report(up.name, up.getvalue())


def _say(e: Exception) -> str:
    return T({"type": "k_type", "open": "k_open", "big": "k_big", "scanned": "k_scan"}.get(str(e), "k_open"))


def _line(code: str, item: tuple) -> tuple[str, str]:
    """One thing that was found as (what, the other side of it)."""
    text, info = item[1], item[2] if len(item) > 2 else {}
    ko = lang() == "ko"
    if code == "toc":
        return text, f"{info['toc']}{'쪽' if ko else ''} → {info['real']}{'쪽' if ko else ''}"
    if code == "sums":
        kind, name, want = info["why"]
        return text, {"col": f"{name} {'합은' if ko else 'adds up to'} {want}", "row": "가로 합이 달라요" if ko else "the row adds up to something else",
                      "mul": f"{'단가 × 수량은' if ko else 'price × quantity is'} {want}"}[kind]
    if code == "numbers":
        return text, (f"{info['after']} 다음" if ko else f"after {info['after']}")
    if code == "words":
        return text, f"{info['from']} → {info['to']}"
    if code in ("days", "particles"):
        return text, f"→ {info['to']}" if info.get("to") else ("없는 날짜" if ko else "no such date")
    if code == "annexes":
        n = f"{'별첨' if ko else 'Annex'} {info['no']}"
        why = {"nofile": ("not in the list", "목록에 없어요"), "nocall": ("not called in the text", "본문에서 안 불러요"), "gap": ("skipped", "건너뛰었어요")}
        return f"{n}. {text}" if text else n, L(why[info["why"]])
    if code == "ids":
        return L(IDS[info["id"]]), f"{info['n']}{'개' if ko else ''}"
    if code == "cut":
        return text, L({"cut": ("cut mid row", "행 가운데서 잘려요"), "lost": ("lower part lost", "아래쪽이 안 보여요")}[info["why"]])
    if code == "colours":
        return text, f"{info['n']}{'곳' if ko else ''}"
    if code == "blank":
        return T("k_p", n=item[0]), ""
    return text, ""


def _finding(f: rc.Found, i: int) -> None:
    title, note = CHECKS[f.code]
    n = f" · {f.info['mb']}MB" if f.code == "pictures" else f" · {f.n}" if f.n and f.code != "pages" else ""
    with st.expander(L(title) + n, key=f"fr_f_{f.code}_{i}"):
        rows = []
        for item in f.items[:30]:
            what, other = _line(f.code, item)
            page = f'<span class="u-when">{ui.esc(T("k_p", n=item[0]))}</span>' if item[0] and f.code != "blank" else ""
            rows.append(f'<div class="u-row slim">{page}<div class="grow"><div class="t">{ui.esc(what)}</div></div>'
                        + (f'<div class="r">{ui.esc(other)}</div>' if other else "") + "</div>")
        more = T("k_more", n=f.n - 30) if f.n > 30 and len(f.items) > 30 else ""
        st.html(f'<p class="u-note">{ui.esc(L(note))}</p>' + (f'<div class="u-lines u-finds">{"".join(rows)}</div>' if rows else "")
                + (f'<p class="u-note">{ui.esc(more)}</p>' if more else ""))


def _drop_fixed() -> None:
    """The repaired file goes once it is no longer on screen; one left by a closed window goes after an hour."""
    old = ss().pop("fr_fixed", None)
    for f in Path(tempfile.gettempdir()).glob("cohort_fixed_*.hwpx"):
        try:
            if (old and str(f) == old["path"]) or f.stat().st_mtime < time.time() - 3600:
                f.unlink()
        except OSError:                        # another window was quicker
            pass


def _repair(up, found: list[rc.Found], words: list, kind: str) -> None:
    """What can be put right without anyone deciding, chosen item by item, then the file back."""
    by = {f.code: f for f in found}
    can = [("toc", "f_toc", by.get("toc") and by["toc"].level == "fix" and by["toc"].n), ("tables", "f_tables", by.get("cut") and by["cut"].level == "fix" and by["cut"].n),
           ("words", "f_words", by.get("words") and by["words"].level == "fix" and by["words"].n),
           ("pictures", "f_pics", by.get("pictures") and by["pictures"].level == "look" and f"{by['pictures'].info['mb']}MB")]
    can = [c for c in can if c[2]]
    if kind != "hwpx" or not can:
        return
    with ui.card("fr_repair"):
        ui.head(T("f_title"), T("f_cap"))
        row = st.container(horizontal=True, vertical_alignment="center", gap="medium")
        on = {k: row.checkbox(f"{T(label)} ({n})", value=True, key=f"fr_ck_do_{k}") for k, label, n in can}
        if st.button(T("f_go"), key="fr_ck_go", type="primary", disabled=not any(on.values())):
            with st.spinner(T("k_fixing")):
                try:
                    data, done = rc.fix(up.getvalue(), words if on.get("words") else [], tables=on.get("tables", False), toc=on.get("toc", False) or on.get("tables", False),
                                        pictures=on.get("pictures", False))
                except Exception as e:  # noqa: BLE001
                    st.error(P().T("rp_issues", e=e))
                    return
            _drop_fixed()
            f = tempfile.NamedTemporaryFile(prefix="cohort_fixed_", suffix=".hwpx", delete=False)   # on disk, so it does not sit in memory
            f.write(data)
            f.close()
            ss()["fr_fixed"] = {"id": up.file_id, "path": f.name, "done": done, "name": re.sub(r"\.hwpx$", "", up.name, flags=re.I)}
        fixed = ss().get("fr_fixed")
        if fixed and fixed["id"] == up.file_id and os.path.exists(fixed["path"]):
            n = fixed["done"]
            did = {"toc": n["toc"], "tables": n["tables"], "words": sum(n["words"].values()), "pictures": n["pictures"]}
            said = ", ".join(T(f"n_{k}", n=v, a=round(n["before"] / 1e6), b=round(n["after"] / 1e6)) for k, v in did.items() if v)
            st.html(ui.dot(T("f_done", x=said) if said else T("f_none"), "green"))
            tail = "_고침" if lang() == "ko" else "_repaired"
            st.download_button(T("f_get"), lambda path=fixed["path"]: Path(path).read_bytes(), f"{fixed['name']}{tail}.hwpx",
                               mime=P().HWPX_MIME, key="fr_ck_get", on_click="ignore")


def _versions(rows: list[dict]) -> None:
    """Two versions in one language: each changed line above what it was."""
    edit, new, gone = ([x for x in rows if bool(x["old"]) == a and bool(x["new"]) == b] for a, b in ((True, True), (False, True), (True, False)))
    ui.section(T("d_title"))
    if not rows:
        with ui.card("fr_same"):
            st.html(ui.dot(T("d_none"), "green"))
        return
    with ui.card("folds_fr_diff", gap=None):
        for label, items, i in (("d_edit", edit, 0), ("d_new", new, 1), ("d_gone", gone, 2)):
            if not items:
                continue
            with st.expander(T(label, n=len(items)), key=f"fr_d_{i}", expanded=i == 0 and len(items) < 9):
                html = []
                for x in items[:60]:
                    page = f'<span class="u-when">{ui.esc(T("k_p", n=x["page"]))}</span>' if x["page"] else ""
                    a, b = _marked(x["old"], x["new"]) if x["old"] and x["new"] else (ui.esc(x["old"][:300]), ui.esc(x["new"][:300]))
                    html.append(f'<div class="u-row slim">{page}<div class="grow">' + (f'<div class="t">{b}</div>' if b else "")
                                + (f'<div class="{"d" if b else "t"}">{a}</div>' if a else "") + "</div></div>")
                more = f'<p class="u-note">{ui.esc(T("k_more", n=len(items) - 60))}</p>' if len(items) > 60 else ""
                st.html(f'<div class="u-lines u-finds">{"".join(html)}</div>{more}')


def _marked(old: str, new: str) -> tuple[str, str]:
    """Both lines with the words that differ in bold."""
    import difflib
    a, b = re.findall(r"\s+|\S+", old), re.findall(r"\s+|\S+", new)
    x, y = [], []
    for op, i, j, u, v in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        p, q = ui.esc("".join(a[i:j])), ui.esc("".join(b[u:v]))
        x.append(p if op == "equal" or not p.strip() else f"<b>{p}</b>")
        y.append(q if op == "equal" or not q.strip() else f"<b>{q}</b>")
    return "".join(x), "".join(y)


def _languages(rows: list[dict], a_ko: bool) -> None:
    """One report in two languages: per section, what only one of them says. a is the file under check."""
    ui.section(T("x_title"), T("x_cap"))
    na, nb = T("x_ko" if a_ko else "x_en"), T("x_en" if a_ko else "x_ko")
    bad = [x for x in rows if x["a"] is None or x["b"] is None or x["only_a"] or x["only_b"] or x["names"]]
    if not bad:
        with ui.card("fr_same"):
            st.html(ui.dot(T("x_none"), "green"))
        return
    with ui.card("folds_fr_side", gap=None):
        for i, x in enumerate(bad):
            n = len(x["only_a"]) + len(x["only_b"]) + len(x["names"])
            with st.expander(f"{plain_no(x['name'])}. {x['a'] or x['b']}" + (f" · {n}" if n else ""), key=f"fr_x_{i}"):
                if x["a"] is None or x["b"] is None:
                    st.html(f'<p class="u-note">{ui.esc(T("x_miss", f=na if x["b"] is None else nb))}</p>')
                    continue
                facts = [(na, x["a"]), (nb, x["b"])] if x["a"] != x["b"] else []
                facts += [(T("x_a", f=na), " / ".join(x["only_a"][:60]))] if x["only_a"] else []
                facts += [(T("x_a", f=nb), " / ".join(x["only_b"][:60]))] if x["only_b"] else []
                facts += [(T("no_name"), ", ".join(x["names"]))] if x["names"] else []
                ui.facts(facts)


def check(pid: str, r: dict, d: dict) -> None:
    full = layout(r) == "full"
    setup = r.get("setup") or {}
    words = fr.words(setup, lang()) if full else []
    names = [a["title"] for a in fr.annexes(setup, fr.template(d), lang())] if full else []
    _head(pid, r, d, T("check"), T("k_cap"))
    with ui.card("fr_up"):
        a, b = st.columns(2, gap="medium")
        up = a.file_uploader(T("k_file"), type=["hwpx", "pdf"], key=f"fr_ck_file_{pid}", max_upload_size=MAX_MB)
        other = b.file_uploader(T("k_other"), type=["hwpx", "pdf"], key=f"fr_ck_other_{pid}", max_upload_size=MAX_MB)
        b.html(f'<p class="u-note">{ui.esc(T("k_other_cap"))}</p>')
    if ss().get("fr_fixed") and (not up or ss()["fr_fixed"]["id"] != up.file_id):
        _drop_fixed()
    if not up:
        return
    key = hashlib.md5(repr((up.file_id, words, names)).encode()).hexdigest()
    res = ss().get("fr_ck")
    if not res or res["key"] != key:
        with st.spinner(T("k_wait")):
            try:
                rep = _read(up)
                res = {"key": key, "found": rc.check(rep, words, names), "pages": rep.pages, "kind": rep.kind, "ko": rep.ko}
            except Exception as e:  # noqa: BLE001 - whatever is in the file, the page stays up
                res = {"key": key, "error": _say(e)}
        ss()["fr_ck"] = res
    if res.get("error"):
        st.warning(res["error"])
        return
    found = res["found"]
    fix, look = [f for f in found if f.level == "fix"], [f for f in found if f.level in ("look", "skip") and f.code not in ("numbers", "toc")]
    ok = [f for f in found if f.level == "ok"]
    ui.stats([(T("k_pages"), res["pages"] or "-"), (T("k_fix"), len(fix)), (T("k_look"), len(look)), (T("k_ok"), len(ok))])
    if not fix:
        with ui.card("fr_fine"):
            st.html(ui.dot(T("k_fine"), "green"))
    _repair(up, found, words, res["kind"])
    for title, items, name in ((T("k_fix"), fix, "folds_fr_fix"), (T("k_look"), look, "folds_fr_look")):
        if items:
            ui.section(title)
            with ui.card(name, gap=None):
                for i, f in enumerate(items):
                    _finding(f, i)
    if ok:
        st.html(f'<div class="u-ok">{ui.dot(T("k_oklist"), "green")}<p>{ui.esc(", ".join(L(CHECKS[f.code][0]) for f in ok))}</p></div>')
    if other:
        k2 = f"{up.file_id}|{other.file_id}"
        cmp_ = ss().get("fr_cmp")
        if not cmp_ or cmp_["key"] != k2:
            with st.spinner(T("k_wait")):
                try:
                    one, two = _read(up), _read(other)
                    same = one.ko == two.ko
                    cmp_ = {"key": k2, "same": same, "rows": rc.changes(two, one) if same else rc.side_by_side(one, two), "ko": one.ko}
                except Exception as e:  # noqa: BLE001
                    cmp_ = {"key": k2, "error": _say(e)}
            ss()["fr_cmp"] = cmp_
        if cmp_.get("error"):
            st.warning(cmp_["error"])
        elif cmp_["same"]:
            _versions(cmp_["rows"])
        else:
            _languages(cmp_["rows"], cmp_["ko"])


# ---------------------------------------------------------------- 4. hand in
def pack(pid: str, r: dict, d: dict) -> None:
    full = layout(r) == "full"
    names = [a["title"] for a in fr.annexes(r.get("setup") or {}, fr.template(d), lang())] if full else []
    _head(pid, r, d, T("pack"), T("p_cap"))
    front = front_of(r, d)
    PACK(annexes=names, name=f"{d.get('name') or ''} {front['doc_name']}".strip(), lang=lang(), key=f"fr_pack_{pid}_{lang()}", default=None)
