#!/usr/bin/env python3
"""Make Cohort's documents outside the app: a 견적서 from an official letter (공문), and a program's reports
(결과보고서 in the government layout, 중간 보고서, 제안서) from its data. It also checks, repairs and compares a
finished report (.hwpx or PDF).

It uses the app's own code (gongmun.py to read letters, programs.py to gather a program's figures, docgen.py and
finalreport.py to write the 한글 files, reportcheck.py to check them), so a document made here matches one made in the app.

    python tools/cohort_docs.py facts 공문.pdf
    python tools/cohort_docs.py quote 공문.pdf --out 견적서.hwpx [--items items.json] [--set to=…] [--org org.json]
    python tools/cohort_docs.py report --bundle bundle.json --dump sections.json
    python tools/cohort_docs.py report --bundle bundle.json --sections sections.json --out 결과보고서.hwpx
    python tools/cohort_docs.py report --bundle bundle.json --layout full --dump sections.json      (정부 최종보고서)
    python tools/cohort_docs.py check 최종보고서.hwpx [--against Final_Report_Eng.pdf] [--words words.json]
    python tools/cohort_docs.py fix 최종보고서.hwpx --out 고친파일.hwpx [--words words.json]
    python tools/cohort_docs.py render 결과보고서.hwpx --out-dir pages

bundle.json is one export of the program from the database (see BUNDLE_SQL below): the program document, its
intake records, its saved final report (cover, letter and spent amounts), the directory rows of its startups,
its business matching events and their statuses, and our company's details.

render needs LibreOffice with the H2Orestart extension (apt-get install -y libreoffice-h2orestart). Its pages
are an approximation of what 한글 draws (fonts are substituted, and it prints stray marks before numbered
headings that 한글 does not draw).
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import subprocess
import sys
import warnings
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore")
logging.disable(logging.WARNING)            # Streamlit warns about running without `streamlit run`

import streamlit as st  # noqa: E402

BUNDLE_SQL = r"""
-- One program as a single JSON value. Replace :pid with the program id (bm_docs kind 'program').
select jsonb_build_object(
  'pid', p.id,
  'program', p.data::jsonb,
  'intake', (select coalesce(jsonb_agg(i.data::jsonb), '[]'::jsonb) from bm_docs i
             where i.kind = 'intake' and i.parent = p.id and not i.archived),
  'report', (select r.data::jsonb from bm_docs r where r.kind = 'report' and r.id = p.id || ':final' and not r.archived),
  'org', (select o.data::jsonb from bm_docs o where o.kind = 'settings' and o.id = 'org' and not o.archived),
  'startups', (select coalesce(jsonb_agg(jsonb_build_object(
                 'Company (EN)', x->>'Company (EN)', 'Company (KR)', x->>'Company (KR)', 'CEO', x->>'CEO',
                 'Tags', x->>'Tags', 'Stage', x->>'Stage', 'Location', x->>'Location', 'Raised', x->>'Raised',
                 'Website', x->>'Website', 'One-liner', x->>'One-liner', 'One-liner (KR)', x->>'One-liner (KR)')), '[]'::jsonb)
               from bm_directory d, jsonb_array_elements((d.data::jsonb)->'rows') x where d.kind = 'startup'),
  'events', (select coalesce(jsonb_agg(jsonb_build_object('id', e.id, 'name', e.name,
                 'meetings', (e.data::jsonb)->'result'->'meetings', 'days', (e.data::jsonb)->'days',
                 'hosts', (select coalesce(jsonb_agg(jsonb_build_object('Name', h->>'Name', 'Type', h->>'Type')), '[]'::jsonb)
                           from jsonb_array_elements(coalesce((e.data::jsonb)->'hosts', '[]'::jsonb)) h))), '[]'::jsonb)
             from bm_events e where e.id in (select jsonb_array_elements_text(coalesce((p.data::jsonb)->'events', '[]'::jsonb)))),
  'statuses', (select coalesce(jsonb_object_agg(it.item_id, it.value), '{}'::jsonb) from bm_event_items it
               where it.kind = 'status' and it.value <> ''
                 and it.event_id in (select jsonb_array_elements_text(coalesce((p.data::jsonb)->'events', '[]'::jsonb))))
) as bundle
from bm_docs p where p.kind = 'program' and p.id = ':pid';
"""


def norm(t) -> str:
    return re.sub(r"\s+", " ", str(t or "").strip().lower())


def setup(lang: str):
    """The app's modules, run without Streamlit's server: the language is set and the helpers the app normally
    passes in are filled with plain ones."""
    st.session_state["lang"] = lang
    import programs
    programs.API.update(norm=norm, me=lambda: "Claude", store=lambda: None,
                        dir_name=lambda kind, r: (r.get("Company (EN)") or r.get("Company (KR)") or "?")
                        if kind == "startup" else (r.get("Organisation") or "?"))
    return programs


# ---------------------------------------------------------------------------------------------- facts / quote
def cmd_facts(a) -> None:
    import gongmun
    text = gongmun.read_text(a.file, Path(a.file).read_bytes())
    f = gongmun.parse(text)
    print(json.dumps({**f, "recipient": gongmun.recipient(f)}, ensure_ascii=False, indent=1, default=str))
    if a.text:
        print("\n----- text -----\n" + text)


def cmd_quote(a) -> None:
    import docgen
    import gongmun
    programs = setup(a.lang)
    q = {"currency": "KRW", "vat": True, "items": [], "date": date.today().isoformat(),
         "no": f"PNP-{date.today():%Y%m%d}-01", "valid_days": 30}
    if a.file:
        f = gongmun.parse(gongmun.read_text(a.file, Path(a.file).read_bytes()))
        programs.gm_quote_fill(q, f)
        print(json.dumps({k: v for k, v in f.items() if v}, ensure_ascii=False, default=str), file=sys.stderr)
    if a.items:   # the items as decided (they replace the ones read from the letter)
        items = json.loads(Path(a.items).read_text(encoding="utf-8"))
        q["items"] = [{"id": f"i{i}", "cat": it.get("cat", ""), "item": it.get("item", ""), "spec": it.get("spec", ""),
                       "qty": it.get("qty", 1), "unit": it.get("unit", "식"), "price": it.get("price", 0),
                       "note": it.get("note", "")} for i, it in enumerate(items)]
    for kv in a.set or []:
        k, _, v = kv.partition("=")
        q[k] = (v.lower() in ("1", "true", "yes", "y")) if k == "vat" else (int(v) if k == "valid_days" else v)
    org = json.loads(Path(a.org).read_text(encoding="utf-8")) if a.org else {}
    data, issues = docgen.quote_hwpx(q, org, a.lang)
    out = Path(a.out or f"견적서_{str(q.get('title') or 'quote').strip('「」 ')}.hwpx")
    out.write_bytes(data)
    sub, vat, tot = docgen.quote_totals(q)
    print(json.dumps({"out": str(out), "issues": issues, "items": len(q["items"]), "subtotal": sub, "vat": vat,
                      "total": tot, "in_words": f"일금 {docgen.kor_amount(tot)}원정", "quote": q},
                     ensure_ascii=False, indent=1, default=str))


# ---------------------------------------------------------------------------------------------- report
def matching_stats(events: list, statuses: dict, assume_done: bool) -> dict:
    """Meetings of the program's events by status, overall and per startup (as the app counts them, using the
    statuses saved during the event; with assume_done, a meeting with no status counts as done)."""
    out = {"events": [], "total": 0, "by": {}, "partners": set(), "startups": {}, "meetings": [], "types": {}}
    for ev in events or []:
        meetings, days = ev.get("meetings") or [], ev.get("days") or []
        if not meetings:
            continue
        out["events"].append(ev.get("name") or ev.get("id"))
        out["types"].update({str(h.get("Name") or "").strip(): h.get("Type") for h in ev.get("hosts") or [] if h.get("Type")})
        for m in meetings:
            if not isinstance(m, dict) or not m.get("startup") or not m.get("host"):
                continue
            stt = statuses.get(f"{m['startup']}|{m['host']}") or ("Done" if assume_done else "Scheduled")
            out["total"] += 1
            out["by"][stt] = out["by"].get(stt, 0) + 1
            out["partners"].add(m["host"])
            e = out["startups"].setdefault(norm(m["startup"]), {"name": m["startup"], "total": 0, "done": 0,
                                                                "noshow": 0, "by": {}, "partners": []})
            e["total"] += 1
            e["by"][stt] = e["by"].get(stt, 0) + 1
            e["done"] += stt == "Done"
            e["noshow"] += stt == "No-Show"
            if stt == "Done":
                e["partners"].append(m["host"])
            n = m.get("day") if isinstance(m.get("day"), int) else 0
            out["meetings"].append({"startup": m["startup"], "key": norm(m["startup"]), "host": m["host"], "status": stt,
                                    "date": str((days[n] or {}).get("date") or "")[:10] if 0 <= n < len(days) else ""})
    return out


def full_report(a, c: dict, d: dict, saved: dict, org: dict, stats: dict) -> None:
    """The government final report (정부 최종보고서), as the app's Reports tab makes it."""
    import finalreport as fr
    c.update(org=org, setup=saved.get("setup") or {}, counts=saved.get("counts") or {},
             partner_types={k.lower(): v for k, v in stats["types"].items()})
    for name in ("setup", "counts"):
        if getattr(a, name):
            c[name] = json.loads(Path(getattr(a, name)).read_text(encoding="utf-8"))
    x = fr.Data(c)
    keys = [s["key"] for ch in x.plan for s in ch["sections"]]
    mine, auto = saved.get("sections") or {}, saved.get("auto") or {}
    sections = {k: mine[k] if mine.get(k) and mine[k] != auto.get(k) else fr.build(k, c, x) for k in keys}
    if a.sections:
        sections.update({k: v for k, v in json.loads(Path(a.sections).read_text(encoding="utf-8")).items() if isinstance(v, str)})
    if a.dump:
        Path(a.dump).write_text(json.dumps(sections, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"dumped": a.dump, "sections": [
            {"key": s["key"], "title": f"{fr.ROMAN[ch['no'] - 1]}-{s['no']}. {s['title']}", "to_write": fr.left(sections[s["key"]]),
             "guide": fr.guide(s["key"], a.lang)} for ch in x.plan for s in ch["sections"]],
            "rules": [" / ".join(v for v in r if v) for r in fr.RULES[a.lang]], "annexes": [v["title"] for v in x.annexes],
            "front": c["front"]}, ensure_ascii=False, indent=1, default=str))
        if not a.out:
            return
    data, issues = fr.to_hwpx(sections, c["setup"], d, c["front"], a.lang)
    out = Path(a.out or f"{d.get('name') or 'program'} {'최종보고서' if a.lang == 'ko' else 'Final Report'}.hwpx")
    out.write_bytes(data)
    print(json.dumps({"out": str(out), "issues": issues, "bytes": len(data), "to_write": sum(fr.left(v) for v in sections.values())},
                     ensure_ascii=False))


def cmd_report(a) -> None:
    import docgen
    programs = setup(a.lang)
    b = json.loads(Path(a.bundle).read_text(encoding="utf-8"))
    if isinstance(b, list):   # the SQL tool's [{"bundle": {...}}]
        b = b[0]
    b = b.get("bundle", b)
    d, pid = b["program"], b.get("pid") or "program"
    rows = b.get("startups") or []
    stats = matching_stats(b.get("events") or [], b.get("statuses") or {}, a.assume_done)
    programs.API["dir_rows"] = lambda kind: rows if kind == "startup" else []
    programs.API["matching_stats"] = lambda ids: stats if stats["events"] else None
    st.session_state["_pg_cache"] = {("ik", pid): {norm(x.get("startup")): x for x in b.get("intake") or []}}
    asof = date.fromisoformat(a.asof) if a.asof else date.today()
    kind = a.kind
    c = programs.report_context(pid, d, kind, asof)
    saved = b.get("report") or {}
    if kind == "final":
        front = {**programs.gov_front_defaults(d), **{k: v for k, v in (saved.get("front") or {}).items() if v}}
        org = b.get("org") or {}
        front["org"] = front.get("org") or org.get("name") or ""
        front["ceo"] = front.get("ceo") or org.get("ceo") or ""
        if a.front:
            front.update(json.loads(Path(a.front).read_text(encoding="utf-8")))
        c["front"] = front
        c["spend"] = saved.get("spend") or {}
        if a.spend:
            c["spend"] = json.loads(Path(a.spend).read_text(encoding="utf-8"))
        if (a.layout or saved.get("layout")) == "full":
            if front.get("doc_name") == programs.T("rp_doc_final"):   # the short layout's own name
                front["doc_name"] = ""
            full_report(a, c, d, saved, org, stats)
            return
    titles = docgen.section_titles(kind, a.lang)
    sections = {k: docgen.build_section(k, c) for k, _ in titles}
    if a.sections:   # written text replaces what the data alone gives
        sections.update({k: v for k, v in json.loads(Path(a.sections).read_text(encoding="utf-8")).items()
                         if isinstance(v, str)})
    if a.dump:
        Path(a.dump).write_text(json.dumps(sections, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"dumped": a.dump, "sections": [k for k, _ in titles],
                          "front": c.get("front"), "kpis": [{k: v.get(k) for k in ("name", "target_s", "actual_s", "rate_s")}
                                                             for v in c["kpis"]],
                          "matching": {**stats, "partners": sorted(stats["partners"]), "startups": len(stats["startups"])},
                          "startups": len(c["startups"]), "outcomes": len(c["outcomes"])},
                         ensure_ascii=False, indent=1, default=str))
        if not a.out:
            return
    if kind == "final":
        md = docgen.gov_markdown(kind, sections, a.lang)
        data, issues = docgen.gov_hwpx(md, {**c["front"], "doc_name": "결과보고서" if a.lang == "ko" else "Final report",
                                            "toc": True, "letter": True}, a.lang)
    else:
        title = a.title or f"{d.get('name')} {programs.T('rp_doc_' + kind)}"
        md = docgen.report_markdown(title, kind, sections, a.lang)
        data, issues = docgen.to_hwpx(md, a.byline or f"{docgen.kdate(asof)}  {d.get('pm') or 'Plug and Play'}")
    if a.md_out:
        Path(a.md_out).write_text(md, encoding="utf-8")
    out = Path(a.out or f"{d.get('name') or 'program'} {'결과보고서' if kind == 'final' else kind}.hwpx")
    out.write_bytes(data)
    print(json.dumps({"out": str(out), "issues": issues, "bytes": len(data)}, ensure_ascii=False))


# ---------------------------------------------------------------------------------------------- check / fix
def _words(path: str | None) -> list[tuple[str, list[str]]]:
    """{"the form to use": ["a form to change", ...]} from a JSON file."""
    return [(k, [v] if isinstance(v, str) else list(v)) for k, v in json.loads(Path(path).read_text(encoding="utf-8")).items()] if path else []


def cmd_check(a) -> None:
    import reportcheck as rc
    r = rc.Report(Path(a.file).name, Path(a.file).read_bytes())
    ko = a.lang == "ko"
    setup(a.lang)
    from finalview import CHECKS
    print(f"{r.name}: {r.pages} {'쪽' if ko else 'pages'}")
    for f in rc.check(r, _words(a.words), a.annex or []):
        print(f"[{f.level}] {CHECKS[f.code][0][1 if ko else 0]}" + (f" ({f.n})" if f.n else ""))
        for page, text, *more in f.items if f.level in ("fix", "look") else []:
            print(f"    {page or '-'}: {text}" + (f"  {json.dumps(more[0], ensure_ascii=False)}" if more and more[0] else ""))
    if not a.against:
        return
    o = rc.Report(Path(a.against).name, Path(a.against).read_bytes())
    print(f"\n{r.name} / {o.name}")
    if o.ko == r.ko:                           # an older version of the same report
        for x in rc.changes(o, r):
            print(f"    {x['page'] or '-'}: - {x['old']}\n         + {x['new']}")
        return
    for x in rc.side_by_side(r, o):
        if x["a"] is None or x["b"] is None or x["only_a"] or x["only_b"] or x["names"]:
            print(f"    {x['name']} {x['a'] or '-'} / {x['b'] or '-'}  1: {x['only_a']}  2: {x['only_b']}  names: {x['names']}")


def cmd_fix(a) -> None:
    import reportcheck as rc
    data, done = rc.fix(Path(a.file).read_bytes(), _words(a.words), pictures=not a.keep_pictures)
    out = Path(a.out or Path(a.file).with_name(Path(a.file).stem + "_고침.hwpx"))
    out.write_bytes(data)
    print(json.dumps({"out": str(out), **{k: dict(v) if isinstance(v, dict) else v for k, v in done.items()}}, ensure_ascii=False))


# ---------------------------------------------------------------------------------------------- render
def cmd_render(a) -> None:
    """Pages as pictures, to look at the layout (LibreOffice + H2Orestart; an approximation of 한글)."""
    src = Path(a.file).resolve()
    out = Path(a.out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "SAL_DISABLESKIA": "1"}
    subprocess.run(["soffice", "--headless", "--norestore", "--convert-to", "pdf", "--outdir", str(out), str(src)],
                   env=env, check=False, timeout=240, capture_output=True)
    pdf = out / (src.stem + ".pdf")
    if not pdf.exists():
        sys.exit("render: LibreOffice made no PDF (is libreoffice-h2orestart installed?)")
    subprocess.run(["pdftoppm", "-r", str(a.dpi), "-png", str(pdf), str(out / src.stem)], check=True)
    pages = sorted(out.glob(src.stem + "-*.png"))
    sheet = None
    try:
        from PIL import Image
        ims = [Image.open(p) for p in pages[:12]]
        if ims:
            w, h = ims[0].size
            cols = min(4, len(ims))
            rows_n = (len(ims) + cols - 1) // cols
            canvas = Image.new("RGB", (cols * (w + 8), rows_n * (h + 8)), "#777777")
            for i, im in enumerate(ims):
                canvas.paste(im, ((i % cols) * (w + 8), (i // cols) * (h + 8)))
            sheet = out / f"{src.stem}_sheet.png"
            canvas.save(sheet)
    except Exception:  # noqa: BLE001
        pass
    print(json.dumps({"pdf": str(pdf), "pages": [str(p) for p in pages], "sheet": str(sheet) if sheet else None},
                     ensure_ascii=False, indent=1))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("facts", help="what a 공문 says, as JSON")
    p.add_argument("file")
    p.add_argument("--text", action="store_true", help="print the letter's text too")
    p.set_defaults(fn=cmd_facts)
    p = sub.add_parser("quote", help="a 견적서 (.hwpx), from a 공문 and/or items")
    p.add_argument("file", nargs="?", help="the 공문 (PDF, hwp, hwpx, docx, txt)")
    p.add_argument("--items", help="JSON list of {item, spec, qty, unit, price, note, cat}")
    p.add_argument("--set", action="append", help="key=value for to, title, period, terms, notes, no, date, valid_days, vat")
    p.add_argument("--org", help="JSON of our company: name, ceo, biz_no, address, biz_type, biz_item, tel, email, contact")
    p.add_argument("--lang", default="ko")
    p.add_argument("--out")
    p.set_defaults(fn=cmd_quote)
    p = sub.add_parser("report", help="a program's report (.hwpx) from a database bundle")
    p.add_argument("--bundle", required=True)
    p.add_argument("--kind", default="final", choices=["final", "interim", "proposal"])
    p.add_argument("--sections", help="JSON {section key: Markdown} that replaces sections")
    p.add_argument("--front", help="JSON for the cover and letter: title, to, project, date, org, ceo")
    p.add_argument("--spend", help="JSON {quote item id: amount spent}")
    p.add_argument("--layout", choices=["simple", "full"], help="full: the government final report (정부 최종보고서); "
                   "default: what the program's report uses, else simple")
    p.add_argument("--setup", help="full: JSON {words, annexes, use, titles, goal_inv, goal_biz}")
    p.add_argument("--counts", help="full: JSON {mentoring | attendance | booth: {startup in small letters: {column: number}}}")
    p.add_argument("--asof", help="YYYY-MM-DD (default today)")
    p.add_argument("--assume-done", action="store_true", help="meetings with no status count as done")
    p.add_argument("--title")
    p.add_argument("--byline")
    p.add_argument("--dump", help="write the sections as JSON (to edit, then pass back with --sections)")
    p.add_argument("--md-out")
    p.add_argument("--lang", default="ko")
    p.add_argument("--out")
    p.set_defaults(fn=cmd_report)
    p = sub.add_parser("check", help="what is wrong in a finished report (.hwpx or PDF)")
    p.add_argument("file")
    p.add_argument("--against", help="an older version (shows what changed) or the other language (numbers and names that differ)")
    p.add_argument("--words", help='JSON {"form to use": ["form to change", ...]}')
    p.add_argument("--annex", action="append", help="title of an attachment, once for each in order")
    p.add_argument("--lang", default="ko", help="language of what is printed")
    p.set_defaults(fn=cmd_check)
    p = sub.add_parser("fix", help="repair a .hwpx: contents page numbers, tables cut at a page end, settled words, heavy photos")
    p.add_argument("file")
    p.add_argument("--words", help='JSON {"form to use": ["form to change", ...]}')
    p.add_argument("--keep-pictures", action="store_true", help="leave the photos as they are")
    p.add_argument("--out")
    p.set_defaults(fn=cmd_fix)
    p = sub.add_parser("render", help="pages of a .hwpx as PNG pictures")
    p.add_argument("file")
    p.add_argument("--out-dir", default="pages")
    p.add_argument("--dpi", type=int, default=50)
    p.set_defaults(fn=cmd_render)
    p = sub.add_parser("sql", help="print the SQL that exports one program as a bundle")
    p.set_defaults(fn=lambda a: print(BUNDLE_SQL))
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
