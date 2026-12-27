"""The final report of a program for a public office, laid out and written the way one that was really submitted is.

What finishing such a report by hand taught is kept here, so the next one starts from it:

* CHAPTERS and SECTIONS: the order an office reads it in, and for each section what has to be in it (`guide`). A program's
  template chooses the sections; each can be left out or renamed, and every number and reference follows.
* setup: what to settle before the first line is written (names and words, goals, attachments), because settling them one
  by one is what turns one report into twenty versions.
* build(): a first text for every section from the program's data. Where only a person knows, a line starts with ✎.
* RULES: how the lines are written, for people and for the AI.
* to_hwpx(): the 한글 file. Its contents page already has the real page numbers and no table loses a row at a page end.

No Streamlit here: finalview.py draws it, tools/cohort_docs.py uses it from the command line. Checking a finished file is
reportcheck.py.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import date, timedelta

import company
import docgen
from docgen import esc, kdate, md_table, money
from reportcheck import MARK, ROMAN, particle, rewrite

# ---------------------------------------------------------------- chapters and sections
CHAPTERS = {1: ("프로그램 개요 및 참여기업 선발", "Program overview and selection"),
            2: ("주요 추진 내용 및 성과", "What was done and achieved"),
            3: ("세부 운영 내용", "Operations in detail"),
            4: ("데모데이 운영 결과", "Demo day"),
            5: ("시설 및 참여기업 지원", "Facilities and support"),
            6: ("운영기관 및 운영인력", "Organisation and staff"),
            7: ("사업비 내역", "Budget"),
            8: ("문제점 및 향후 계획", "Issues and next steps")}
CHAPTERS_FOR = {"expo": {4: ("부대행사 운영 결과", "Side events")}, "matching": {4: ("부대행사 운영 결과", "Side events")},
                "blank": {4: ("행사 운영 결과", "Events")}}

A, E, M = "accel", "expo", "matching"
SECTIONS = {  # key: (chapter, title ko, title en, templates it is on for, what goes in it ko, en)
    "f_overview": (1, "사업 개요", "Program overview", (A, E, M),
                   "왜 하는 사업인지, 누가 맡아 무엇을 했는지 한눈에 보여 줘요. 표에는 사업명, 발주기관, 운영기관, 기간, 장소, 규모, 방식을 넣어요.",
                   "Why the program exists, who ran it and what they did, with a table of the basic facts."),
    "f_goals": (1, "추진 목표", "Objectives", (A, E, M),
                "목표를 '이름 : 무엇을 어떻게' 꼴로 서너 줄 적어요. 뒤에 나오는 KPI와 이어져야 해요.",
                "Three or four goals, each as 'name: what and how'. They should lead to the KPIs that follow."),
    "f_select": (1, "참여기업 선발 결과", "Selection of startups", (A, E, M),
                 "몇 곳을 어떤 기준으로 뽑았는지 적어요. 중간에 바뀐 기업이 있으면 사유와 날짜도 넣어요.",
                 "How many were chosen and how. If one was replaced on the way, say when and why."),
    "f_schedule": (2, "추진 일정", "Schedule", (A, E, M),
                   "단계마다 날짜, 한 일, 진행 상황을 한 줄로 적어요.", "One line per stage: dates, what was done, status."),
    "f_changes": (2, "제안서 대비 변경 사항", "Changes from the proposal", (A, E, M),
                  "발주처가 꼭 찾는 표예요. 제안서와 달라진 것마다 사유와 대신 한 일을 적어요.",
                  "The client always looks for this. For each thing that changed, give the reason and what was done instead."),
    "f_kpi": (2, "과업(KPI) 달성 현황", "Deliverables and KPIs", (A, E, M),
              "목표, 실적, 달성률, 상태와 근거가 있는 절까지 한 줄에 넣어요. 못 채운 것은 사유와 후속 계획을 적어요.",
              "Target, result, rate, status and where the evidence is. For a miss, the reason and the follow-up."),
    "f_workshops": (2, "워크숍", "Workshops", (A,),
                    "회차마다 날짜, 주제, 연사(소속), 참여 기업 수를 적어요. 횟수는 KPI와 같아야 해요.",
                    "Date, topic, speaker and how many startups came. The count must match the KPI table."),
    "f_booth": (2, "전시 부스 운영", "The booth", (E,),
                "부스 위치와 규모, 기업별 방문객과 상담 실적을 적어요.", "Where the booth was and its size, and each startup's visitors and talks."),
    "f_mentoring": (2, "멘토링", "Mentoring", (A,),
                    "기업마다 목표와 실제 횟수를 적어요. 횟수는 본문, KPI, 별첨, 사업비에서 모두 같아야 해요.",
                    "Each startup's goal and sessions held. The counts must be the same in the text, KPIs, attachments and budget."),
    "f_matching": (2, "투자자 및 비즈니스 매칭", "Investor and business matching", (A, E, M),
                   "기업마다 누구를 언제 만났는지가 들어가야 해요. 목표를 못 채운 기업은 사유와 대신 지원한 내용을 적어요.",
                   "Whom each startup met and when. Where a goal was missed, the reason and what was done for them instead."),
    "f_products": (2, "제작 결과물(MVP)", "What the startups built", (A,),
                   "기업마다 이번에 만든 것(MVP, 피치덱, 고객 인터뷰)을 한 줄씩 적고 사진이나 링크를 붙여요.",
                   "What each startup made (MVP, pitch deck, customer interviews), with a picture or a link."),
    "f_partners": (2, "협력기관", "Partners", (A, E, M),
                   "함께한 투자자, 대기업, 기관을 구분별로 모아요.", "The investors, corporates and agencies that took part, by type."),
    "f_calendar": (3, "일자별 운영 일정", "Day by day", (A, E, M),
                   "언제 무엇을 했는지 달력으로 보여 줘요. 세로로 길게 합친 칸은 쪽이 넘어갈 때 잘려서 쓰지 않아요.",
                   "A calendar of what happened when. Cells merged over many rows get cut at a page end, so there are none."),
    "f_sessions": (3, "세부 프로그램", "Sessions in detail", (A, E, M),
                   "행사마다 대상, 장소, 진행(연사), 소개, 주요 성과, 사진 4장을 한 묶음으로 넣어요.",
                   "For each event: who it was for, where, who led it, what it was, what came of it, and four photos."),
    "f_attendance": (3, "참여 현황", "Attendance", (A, E),
                     "기업별 참석 횟수를 적어요. 참여가 적은 기업은 사유와 우리가 해 준 일도 적어요.",
                     "How often each startup came. For the ones that came little, why, and what was done for them."),
    "f_outputs": (3, "산출물 및 녹화본", "Outputs and recordings", (A,),
                  "워크숍 결과물과 녹화본이 무엇이고 어디에 있는지 적어요.", "The worksheets and recordings: what there is and where to find it."),
    "f_mentor_fb": (3, "멘토링 결과 및 피드백", "Mentoring feedback", (A,),
                    "기업마다 멘토 이름(소속)과 주요 멘토링 내용, 달라진 점을 적어요.",
                    "Each startup's mentor (and where they work), what they worked on and what changed."),
    "f_followup": (3, "투자·협력 추진 현황", "Investment and partnerships", (A, E, M),
                   "성과 기록에 넣은 MOU, PoC, 투자 검토가 먼저 채워져요. 투자자 평가와 보완할 점, 후속 조치를 기업별로 더해요.",
                   "MOUs, PoCs and investment reviews from the outcome log come first. Add what investors said and what follows."),
    "f_survey": (3, "만족도 조사", "Satisfaction survey", (A, E, M),
                 "응답률과 문항별 점수를 적어요. 안 낸 기업에 다시 요청한 기록도 남겨요.",
                 "The response rate and scores by question, and the record of asking again those who had not answered."),
    "f_demo": (4, "행사 개요", "The event", (A,),
               "행사 이름, 일시, 장소, 대상, 인원을 표로 적어요. 부대행사 탭의 내용이 들어가요.",
               "Name, time, place, audience and head count, from the Side events tab."),
    "f_demo_guests": (4, "참석자 등록 현황", "Registration and attendance", (A,),
                      "구분별로 초청, 등록, 현장 참석 수를 적어요. 부대행사 명단과 체크인에서 세어요.",
                      "Invited, registered and present by type, counted from the guest list and check-ins."),
    "f_demo_run": (4, "진행 내용", "Run of show", (A,), "진행표와 행사 사진을 넣어요.", "The run of show and photos of the event."),
    "f_awards": (4, "우수기업", "Awards", (A,), "뽑힌 기업과 선정 이유, 이어진 지원을 적어요.", "Who won, why, and the support that followed."),
    "f_place": (5, "운영 장소 및 시설", "Venues and facilities", (A, E, M), "쓴 장소마다 용도와 날짜를 적어요.",
                "Each place used: what for and when."),
    "f_support": (5, "참여기업 지원", "Support for the startups", (A, E), "항공, 숙소, 통역, 물류처럼 참여기업에 해 준 일을 적어요.",
                  "Flights, rooms, interpreters, shipping: what was done for the startups."),
    "f_org": (6, "운영기관 소개", "Organisation", (A, E, M), "운영기관이 어떤 곳인지 서너 줄로 소개해요.", "Who we are, in three or four lines."),
    "f_staff": (6, "운영인력", "Staff", (A, E, M), "사람마다 맡은 일을 적어요.", "Who did what."),
    "f_budget": (7, "사업비 집행 내역", "Budget and spending", (A, E, M),
                 "단가와 수량을 곱한 금액, 합계가 모두 맞아야 해요. 견적서 항목과 집행액으로 앱이 계산해요.",
                 "Unit price times quantity and every total must add up. The app works them out from the quote and what was spent."),
    "f_issues": (8, "문제점 및 개선방안", "Issues and improvements", (E, M), "어려웠던 점과 다음에 고칠 점을 짝지어 적어요.",
                 "What was hard, and what to do better next time, side by side."),
    "f_next": (8, "향후 계획", "Next steps", (E, M), "프로그램이 끝난 뒤 언제까지 무엇을 지원할지 적어요.",
               "What support goes on after the program, and until when."),
}
TITLES_FOR = {"expo": {"f_select": ("참가기업 선정 결과", "Selection of startups"), "f_support": ("참가기업 지원", "Support for the startups")}}

# The attachments a report of each kind goes in with: (id, ko, en). The id says which section calls it.
ANNEXES = {
    A: [("outputs", "워크숍 결과물", "Workshop outputs"), ("meetings", "매칭 내역", "Meetings held"),
        ("mentors", "멘토 명단 및 멘토링 내역", "Mentors and mentoring sessions"), ("guests", "데모데이 참석자 명단", "Demo day guests"),
        ("reviews", "기업 실사 및 시장 진출 준비도 보고서", "Due diligence and market readiness"), ("decks", "피치덱", "Pitch decks"),
        ("attendance", "출석부", "Attendance sheets"), ("survey", "종료 설문 결과", "Exit survey"), ("photos", "사진 자료", "Photos")],
    E: [("companies", "참가기업 현황", "Startups"), ("meetings", "비즈매칭 상담 내역", "Meetings held"),
        ("guests", "부대행사 참석자 명단", "Side event guests"), ("survey", "만족도 조사 결과", "Survey results"),
        ("press", "언론 보도", "Press"), ("photos", "사진 자료", "Photos")],
    M: [("companies", "참가기업 현황", "Startups"), ("meetings", "비즈매칭 상담 내역", "Meetings held"),
        ("survey", "만족도 조사 결과", "Survey results"), ("photos", "사진 자료", "Photos")],
}
CALLED_IN = {"outputs": "f_outputs", "meetings": "f_matching", "mentors": "f_mentoring", "guests": "f_demo_guests",
             "reviews": "f_followup", "decks": "f_products", "attendance": "f_attendance", "survey": "f_survey",
             "photos": "f_sessions", "companies": "f_select", "press": "f_booth"}

WORDS = [("1:1 멘토링", "일대일 멘토링, 1대1 멘토링"), ("제안서 대비", "제안 대비"), ("워크숍", "워크샵"),
         ("피칭 클리닉", "피치 클리닉"), ("이노베이션 투어", "혁신 투어")]

RULES = {"ko": [
    ("문장", "~함, ~임, ~예정이나 명사로 끝내요", "참여기업 20개사를 최종 선정함"),
    ("한 줄", "한 줄에 한 가지만 적고 '성공적으로', '크게' 같은 말은 빼요", "멘토링 170회를 진행함"),
    ("날짜", "11. 2. / 11. 2. ~ 12. 2. / 12. 2.(수) / 15:00 ~ 18:30", ""),
    ("숫자", "단위를 꼭 붙여요", "20개사, 170회, 88명, 14곳, 18건"),
    ("이름", "회사와 사람 이름은 영어 그대로, 세션 이름과 설명은 우리말로 써요", ""),
    ("표", "표 안은 짧은 명사로 적고, 같은 내용을 표 두 개로 넣지 않아요", ""),
    ("참조", "다른 곳을 부를 때는 절과 별첨 번호를 써요", "「Ⅲ-7. 만족도 조사」, [별첨 2]"),
    ("영어본", "영어본이 있으면 숫자와 이름은 영어본을 따라요", ""),
], "en": [
    ("Lines", "One point per line, short, in the past tense", "Selected 20 startups"),
    ("Tone", "Leave out 'successfully', 'greatly' and the like", ""),
    ("Dates", "2 November / 2 November to 2 December / Wed 2 December / 15:00 to 18:30", ""),
    ("Numbers", "Always with what they count", "20 startups, 170 sessions, 88 guests"),
    ("Tables", "Short nouns, and never the same facts in two tables", ""),
    ("References", "Point to a section or an attachment by its number", "Section III-7, [Annex 2]"),
    ("Two versions", "Numbers and names are the same in the Korean and the English report", ""),
]}

# Numbers per startup that several sections and the KPIs share: typed once, so they agree everywhere
COUNTS = {
    "mentoring": [("goal", "목표", "Goal"), ("one", "1:1", "One-to-one"), ("pitch", "피칭", "Pitch"), ("expert", "전문가", "Expert"),
                  ("note", "비고", "Notes")],
    "attendance": [("all", "대상", "Sessions"), ("here", "현장", "In person"), ("online", "온라인", "Online"), ("note", "비고", "Notes")],
    "booth": [("item", "전시 품목", "On show"), ("visitors", "방문객(명)", "Visitors"), ("talks", "상담(건)", "Talks"), ("value", "상담액(USD)", "Talks value (USD)"),
              ("deals", "계약 추진액(USD)", "Deals under way (USD)"), ("note", "비고", "Notes")],
}
TYPED = ("item", "note")                      # the columns that hold words, not numbers
MONEY = ("value", "deals")                    # the ones that hold amounts
COUNTS_IN = {"f_mentoring": "mentoring", "f_attendance": "attendance", "f_booth": "booth"}

WORKSHOP = re.compile(r"워크숍|워크샵|교육|세미나|특강|클리닉|강연|패널|workshop|seminar|clinic|lecture|panel|bootcamp", re.I)
DESK_WORK = re.compile(r"제안|계약|견적|보고|정산|선발|선정|확정|모집|접수|섭외|준비|조사|일정 생성|니즈|intake|proposal|contract|quote|report|"
                       r"settle|selection|confirm|outreach|registration|follow-up|logistics|build the schedule|on-site schedule", re.I)


# ---------------------------------------------------------------- setup: what is settled first
def template(program: dict) -> str:
    t = program.get("template") or ""
    return t if t in ANNEXES else A if t == "accel" else "blank" if t == "blank" else E if t == "expo" else M if t == "matching" else "blank"


def default_annexes(tpl: str, lang: str) -> list[dict]:
    return [{"id": i, "title": ko if lang == "ko" else en} for i, ko, en in ANNEXES.get(tpl, ANNEXES[M])]


def default_words(lang: str) -> list[dict]:
    return [{"id": f"w{i}", "ok": ok, "alt": alt} for i, (ok, alt) in enumerate(WORDS, 1)] if lang == "ko" else []


def words(setup: dict, lang: str) -> list[tuple[str, list[str]]]:
    """[(the form to use, [the forms to change into it])]"""
    out = []
    for r in setup["words"] if "words" in setup else default_words(lang):
        alt = [x.strip() for x in re.split(r"[,\n|]", str(r.get("alt") or "")) if x.strip()]
        if str(r.get("ok") or "").strip():
            out.append((str(r["ok"]).strip(), alt))
    return out


def annexes(setup: dict, tpl: str, lang: str) -> list[dict]:
    """The attachments in order. The usual ones follow the language until someone edits the list."""
    return [a for a in (setup["annexes"] if "annexes" in setup else default_annexes(tpl, lang)) if str(a.get("title") or "").strip()]


def _has(program: dict, key: str) -> bool:
    """Whether the program holds something for a section its template leaves out."""
    if key in ("f_demo", "f_demo_guests", "f_demo_run"):
        return bool(program.get("sides"))
    if key == "f_workshops":
        return any(WORKSHOP.search(str(s.get("name"))) for s in program.get("stages") or [])
    return False


def is_on(setup: dict, program: dict, key: str) -> bool:
    use = (setup.get("use") or {}).get(key)
    tpl = template(program)
    return use if isinstance(use, bool) else (tpl in SECTIONS[key][3] or (tpl == "blank" and M in SECTIONS[key][3]) or _has(program, key))


def title(setup: dict, program: dict, key: str, lang: str) -> str:
    own = str((setup.get("titles") or {}).get(key) or "").strip()
    if own:
        return own
    ko, en = TITLES_FOR.get(template(program), {}).get(key) or SECTIONS[key][1:3]
    return ko if lang == "ko" else en


def plan(setup: dict, program: dict, lang: str) -> list[dict]:
    """The report's outline as it stands: [{"no": 1, "title", "sections": [{"key", "no", "title"}]}], numbered without gaps."""
    names = {**CHAPTERS, **CHAPTERS_FOR.get(template(program), {})}
    own = setup.get("chapters") or {}
    out = []
    for ch, pair in names.items():
        secs = [k for k, s in SECTIONS.items() if s[0] == ch and is_on(setup, program, k)]
        if secs:
            out.append({"id": ch, "no": len(out) + 1, "title": str(own.get(str(ch)) or "").strip() or pair[0 if lang == "ko" else 1],
                        "sections": [{"key": k, "no": i, "title": title(setup, program, k, lang)} for i, k in enumerate(secs, 1)]})
    return out


def guide(key: str, lang: str) -> str:
    return SECTIONS[key][4 if lang == "ko" else 5]


def left(text: str) -> int:
    """How many places in a text still wait for a person."""
    return sum(1 for x in str(text or "").splitlines() if MARK in x or re.search(r"확인 ?필요|작성 ?필요|to be confirmed", x))


# ---------------------------------------------------------------- the data behind a report
_WEEK = "월화수목금토일"


def brief(text) -> str:
    """A company's one-line introduction the way a report table puts it: '…를 개발합니다.' as '…를 개발함', '…기술입니다.' as '…기술'."""
    out = []
    for t in re.split(r"(?<=[.!?])\s+", str(text or "").strip()):
        t = t.rstrip(".! ")
        m = re.search(r"([가-힣]?)([가-힣])니다$", t)
        if m:
            head = t[:-3]
            if m[2] == "습":                    # 있습니다, 했습니다
                t = head[:-1] + "도움" if m[1] == "돕" else head + "음"
            elif m[2] == "입" and m[1] not in tuple("높줄보붙쓰직울들모먹섞녹끓속"):   # '이다' after a noun; 높입니다 is a verb
                t = head
            elif (ord(m[2]) - 0xAC00) % 28 == 17:   # a last ㅂ becomes ㅁ: 합니다, 바꿉니다
                t = head + {"듭": "듦", "엽": "엶", "끕": "끎"}.get(m[2], chr(ord(m[2]) - 1))
        out.append(t)
    return ". ".join(out)


def _venue(note) -> str:
    """A stage's note when it is where the stage took place ('Las Vegas'), '' when it is a reminder ('장소 확인 필요')."""
    t = str(note or "").strip()
    reminder = re.search(r"확인|미정|임시|예정|필요|준비|요청|\?|\b(?:TBD|TBC|tentative|confirm|need|check|pending)\b|(?:함|됨|냄|음|완료|정리|확정|진행|협의|논의|제출|하기|할 것|다|요|중)\.?$", t, re.I)
    return "" if "\n" in t or len(t) > 60 or reminder else t


def _date(v) -> date | None:
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


class Data:
    """A program as the sections read it. `c` is programs.report_context() with front, spend, setup, counts, org and
    partner types added."""

    def __init__(self, c: dict):
        self.c, self.p, self.lang = c, c["program"], c["lang"]
        self.ko = self.lang == "ko"
        self.setup, self.front = c.get("setup") or {}, c.get("front") or {}
        self.tpl = template(self.p)
        self.plan = plan(self.setup, self.p, self.lang)
        self.words = words(self.setup, self.lang)
        self.annexes = annexes(self.setup, self.tpl, self.lang)
        self.startups = [{**s, "name": self.name(s["name"]), "one_liner": brief(s.get("one_liner"))} for s in c["startups"]]
        self.n = len(self.startups)
        self.asof, self.start, self.end = _date(c.get("asof")), _date(self.p.get("start")), _date(self.p.get("end"))

    # words and numbers in the report's language
    def t(self, ko: str, en: str) -> str:
        return ko if self.ko else en

    def ask(self, ko: str, en: str) -> str:
        return f"{MARK} {ko if self.ko else en}"

    def table(self, head: list[tuple[str, str]], rows: list[list], fill: int = 0) -> str:
        """A table with its headings in both languages; `fill` empty rows show its shape while there is nothing to put in."""
        rows = rows or [[""] * len(head)] * fill
        return md_table([h[0 if self.ko else 1] for h in head], rows, blank=" ")

    def name(self, n) -> str:
        """A company under the name settled for the report."""
        n = str(n or "").strip()
        low = n.lower()
        return next((ok for ok, alt in self.words if low in [a.lower() for a in alt]), n)

    def day(self, v, week: bool = False) -> str:
        d = _date(v)
        if not d:
            return ""
        if self.ko:
            return f"{d.month}. {d.day}." + (f"({_WEEK[d.weekday()]})" if week else "")
        return (f"{d:%a} " if week else "") + f"{d.day} {d:%B}"

    def span(self, a, b, week: bool = False) -> str:
        x, y = self.day(a, week), self.day(b, week)
        return x if x == y or not y else y if not x else f"{x} ~ {y}" if self.ko else f"{x} to {y}"

    def full(self, v) -> str:
        d = _date(v)
        return "" if not d else kdate(d) if self.ko else f"{d.day} {d:%B} {d.year}"

    def of(self, n: int) -> str:
        return f"{n}개사" if self.ko else f"{n} startup{'' if n == 1 else 's'}"

    # references that keep up with the outline and the list of attachments
    def ref(self, key: str) -> str:
        for ch in self.plan:
            for s in ch["sections"]:
                if s["key"] == key:
                    return f"{ROMAN[ch['no'] - 1]}-{s['no']}"
        return ""

    def annex(self, id_: str) -> str:
        n = next((i for i, a in enumerate(self.annexes, 1) if a.get("id") == id_), 0)
        return "" if not n else f"[별첨 {n}]" if self.ko else f"[Annex {n}]"

    def see(self, id_: str) -> str:
        """The line that sends the reader to an attachment, or '' when the report has none of that kind."""
        a = self.annex(id_)
        if not a:
            return ""
        what = next(x["title"] for x in self.annexes if x.get("id") == id_)
        return f"※ 자세한 내용은 {a} {esc(what)} 참조" if self.ko else f"※ Details in {a} {esc(what)}"

    # what happened
    def partner_type(self, host: str) -> str:
        return (self.c.get("partner_types") or {}).get(str(host).strip().lower()) or ""

    def is_investor(self, host: str) -> bool:
        return self.partner_type(host) == "Investor"

    def meetings(self) -> list[dict]:
        """Meetings that took place, by date (all of them while no status says otherwise)."""
        every = self.c["matching"].get("meetings") or []
        done = [m for m in every if m.get("status") == "Done"]
        return sorted(done or [m for m in every if m.get("status") != "No-Show"], key=lambda m: (m.get("date") or "9", m["startup"]))

    def met(self, key: str) -> dict:
        """One startup's meetings: {"inv": n, "biz": n, "who": [(partner, date)]}. Without dates it falls back on the counts."""
        rows = [m for m in self.meetings() if m.get("key") == key]
        if not rows:
            s = self.c["matching"]["startups"].get(key) or {}
            rows = [{"host": h, "date": ""} for h in s.get("partners") or []]
        inv = sum(1 for m in rows if self.is_investor(m["host"]))
        return {"inv": inv, "biz": len(rows) - inv, "who": [(self.name(m["host"]), m.get("date") or "") for m in rows]}

    def events(self) -> list[dict]:
        """Dated events, earliest first: what the program's schedule holds that is not desk work, matching days, side events."""
        out = []
        for s in self.p.get("stages") or []:
            a, b = _date(s.get("start")) or _date(s.get("due")), _date(s.get("due")) or _date(s.get("start"))
            n = str(s.get("name") or "").strip()
            if not a or not n or DESK_WORK.search(n) and not WORKSHOP.search(n) or (b - a).days > 14:
                continue
            out.append({"date": a, "end": b, "time": "", "name": n, "place": _venue(s.get("note")),
                        "who": str(s.get("owner") or "").strip(), "kind": "workshop" if WORKSHOP.search(n) else "event"})
        held = Counter(_date(m["date"]) for m in self.meetings() if m.get("date"))
        runs: list[list[date]] = []
        for day in sorted(d for d in held if not any(e["date"] <= d <= e["end"] and re.search(r"매칭|matching", e["name"], re.I) for e in out)):
            if runs and (day - runs[-1][-1]).days == 1:   # days in a row are one event
                runs[-1].append(day)
            else:
                runs.append([day])
        for r in runs:
            n = sum(held[d] for d in r)
            out.append({"date": r[0], "end": r[-1], "time": "", "name": self.t("1:1 비즈니스 매칭", "One-to-one business matching"), "place": "",
                        "who": "", "kind": "matching", "result": self.t(f"미팅 {n}건 진행", f"{n} meetings held")})
        for ev in self.sides():
            day = _date(ev.get("date"))
            if day:                            # the stage a side event is the outcome of is not an event of its own
                own = {w for w in re.findall(r"[^\W_]{2,}", str(ev.get("name")).lower())}
                out = [e for e in out if not (e["kind"] == "event" and e["date"] <= day <= e["end"]
                                              and own & set(re.findall(r"[^\W_]{2,}", e["name"].lower())))]
                came = sum(1 for g in (ev.get("people") or {}).values() if g.get("came"))
                out.append({"date": day, "end": day, "time": " ~ ".join(x for x in (ev.get("start"), ev.get("end")) if x),
                            "name": ev.get("name") or "", "place": ev.get("venue") or "", "who": ev.get("host") or "", "kind": "side",
                            "for": ev.get("audience") or "", "result": self.t(f"{came}명 참석", f"{came} guests came") if came else ""})
        return sorted(out, key=lambda e: (e["date"], e["end"]))

    def sides(self) -> list[dict]:
        return sorted((self.p.get("sides") or {}).values(), key=lambda e: (str(e.get("date") or "9"), e.get("o", 0)))

    def count(self, what: str, key: str) -> dict:
        return ((self.c.get("counts") or {}).get(what) or {}).get(key) or {}

    def goals(self) -> tuple[float, float]:
        def n(k):
            try:
                return float(self.setup.get(k) or 0)
            except (TypeError, ValueError):
                return 0.0
        return n("goal_inv"), n("goal_biz")

    def over(self) -> bool:
        """The program has ended, so a target below its goal is a miss and not work in progress."""
        return bool(self.end and self.asof and self.asof >= self.end)

    def late(self, s: dict) -> bool:
        return docgen.late(s, self.asof)

    def per_startup(self) -> list[tuple]:
        """Goals set per startup: (what, ko, en, startups that reached it, the goal)."""
        out = []
        ment = [s for s in self.startups if self.ref("f_mentoring") and _n(self.count("mentoring", s["key"]).get("goal"))]
        if ment:
            goals = {_n(self.count("mentoring", s["key"]).get("goal")) for s in ment}
            got = sum(1 for s in ment if sum(_n(self.count("mentoring", s["key"]).get(k)) for k in ("one", "pitch", "expert")) >= _n(
                self.count("mentoring", s["key"]).get("goal")))
            g = f"{_i(min(goals))}" + (f"~{_i(max(goals))}" if len(goals) > 1 else "")
            out.append(("mentoring", "멘토링", "Mentoring", got, self.t(f"{g}회", f"{g} sessions")))
        gi, gb = self.goals()
        if self.c["matching"]["events"]:
            met = [self.met(s["key"]) for s in self.startups]
            if gi:
                out.append(("inv", "투자자 미팅", "Investor meetings", sum(m["inv"] >= gi for m in met), self.t(f"{_i(gi)}건", _i(gi))))
            if gb:
                out.append(("biz", "비즈니스 미팅", "Business meetings", sum(m["biz"] >= gb for m in met), self.t(f"{_i(gb)}건", _i(gb))))
        return out


def _n(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _i(v) -> str:
    """A count in a table cell: empty stays empty, 3.0 is 3."""
    return "" if v in (None, "") else f"{_n(v):,.0f}" if _n(v) == int(_n(v)) else f"{_n(v):,.1f}"


# ---------------------------------------------------------------- the sections
def _overview(x: Data) -> str:
    p, name, client, org = x.p, x.p.get("name") or "", str(x.p.get("client") or "").strip(), str(x.front.get("org") or "").strip()
    what = {A: ("해외 현지 창업 지원", "overseas acceleration"), E: ("해외 전시회 참가 지원", "exhibition support"),
            M: ("비즈니스 매칭 지원", "business matching")}.get(x.tpl, ("기업 지원", "startup support"))
    if x.ko:
        who = " ".join(w for w in (f"{client}{particle(client, '이')} 추진하고" if client else "",
                                   f"{org}{particle(org, '이')} 운영하는" if org else "") if w)
        first = f"- 「{esc(name)}」{particle(name, '은')} {esc(who)} {what[0]} 사업으로, 참여기업 {x.of(x.n)}를 지원함".replace("  ", " ")
    else:
        who = "".join((f", commissioned by {client}" if client else "", f" and run by {org}" if org else ""))
        first = f"- {esc(name)} is {'an' if what[1][0] in 'aeio' else 'a'} {what[1]} program{esc(who)}, with {x.of(x.n)} taking part"
    aims = [s.strip(" -•·□◦") for s in str(p.get("summary") or "").splitlines() if s.strip(" -•·□◦")]
    out = [f"{x.t('□ 사업 추진 배경 및 목적', '□ Background and purpose')}", "", first] + [f"- {esc(a)}" for a in aims]
    if len(aims) < 2:
        out += ["", x.ask("이 사업이 왜 필요한지, 참여기업에 무엇을 남기려 했는지 두세 줄로 적기",
                          "Two or three lines on why the program was needed and what it set out to do for the startups")]
    work = [str(s.get("name")) for s in p.get("stages") or [] if s.get("name") and not re.search(
        r"제안|계약|견적|보고|정산|proposal|contract|quote|report|settle", str(s.get("name")), re.I)]
    if org or work:
        boss = org or x.t(f"({MARK} 기관 이름)", f"({MARK} name of the organisation)")
        line = (f"- {esc(boss)}{particle(boss, '은') if org else '은'} 운영기관으로서 {esc(', '.join(work[:7]))} 업무를 수행함" if x.ko else
                f"- {esc(boss)} ran the program: {esc(', '.join(work[:7]))}")
        out += ["", f"{x.t('□ 운영기관 및 주요 수행 업무', '□ Who ran it and what they did')}", "", line]
    sub, vat, tot = docgen.quote_totals(p.get("quote") or {})
    cost = (f"{money(tot)}원 (부가세 {'포함' if vat else '별도'})" if x.ko else f"KRW {money(tot)} (VAT {'included' if vat else 'excluded'})"
            ) if tot else str(p.get("budget") or "")
    period = f"{x.full(p.get('start'))} ~ {x.full(p.get('end'))}".strip(" ~")
    place = next((n for n, _ in Counter(e["place"] for e in x.events() if e["place"] and e["kind"] != "side").most_common(1)), "")
    rows = [(("사업명", "Program"), name), (("발주기관", "Commissioned by"), client or MARK), (("운영기관", "Run by"), org or MARK),
            (("운영 기간", "Period"), period or MARK), (("운영 장소", "Place"), place or MARK),
            (("운영 규모", "Size"), x.t(f"참여기업 {x.n}개사", x.of(x.n))), (("운영 방식", "Format"), x.t(f"{MARK} 대면, 온라인", f"{MARK} in person, online"))]
    for ev in x.sides()[:3]:
        guests = f"{x.t('초청', 'invited')} {len(ev.get('people') or {}) or ev.get('guests')}{x.t('명', '')}" if ev.get("people") or ev.get("guests") else ""
        rows.append(((ev.get("name") or "",) * 2, ", ".join(s for s in (x.day(ev.get("date"), True), guests) if s)))
    if cost:
        rows.append((("사업비", "Budget"), cost))
    out += ["", f"{x.t('□ 프로그램 개요', '□ At a glance')}", "",
            x.table([("구분", "Item"), ("내용", "Details")], [[k[0 if x.ko else 1], v] for k, v in rows])]
    return "\n".join(out)


def _goals(x: Data) -> str:
    out = [f"{x.t('□ 세부 추진 목표', '□ Goals')}", "",
           x.ask("목표마다 '이름 : 무엇을 어떻게' 꼴로 서너 줄 적기 (예: 현지 시장 검증 : 현지 고객과 업계 관계자를 만나 수요와 사업성을 확인)",
                 "Three or four goals as 'name: what and how' (e.g. Market validation: meet local customers and test demand)")]
    rows = [[k["name"], k["target_s"], x.ref(_kpi_place(k)) or ""] for k in x.c["kpis"] if k.get("target_s") not in (None, "", "-")]
    if rows:
        out += ["", f"{x.t('□ 목표 수치', '□ Targets')}", "",
                x.table([("과업", "Deliverable"), ("목표", "Target"), ("결과가 있는 절", "Results in")], rows)]
    return "\n".join(out)


def _select(x: Data) -> str:
    picked = next((s for s in x.p.get("stages") or [] if re.search(r"선발|선정|확정|selection|confirm", str(s.get("name")), re.I)
                   and not re.search(r"일정|schedule", str(s.get("name")), re.I)), None)
    when = x.full((picked or {}).get("due"))
    out = [f"{x.t('□ 최종 선정 결과', '□ Final selection')}", "",
           x.t(f"- {when + '에 ' if when else ''}참여기업 {x.n}개사를 최종 선정함", f"- {x.of(x.n)} selected{' on ' + when if when else ''}"), "",
           x.ask("모집 방법과 평가 기준(심사위원 수, 배점) 적기. 중간에 바뀐 기업이 있으면 사유와 날짜까지",
                 "How they were recruited and judged (judges, scoring). If one was replaced, when and why"),
           "", f"{x.t('□ 참여기업 현황', '□ The startups')}", ""]
    rows = [[i, s["name"], docgen.tags_text(s.get("tags"), x.lang), s.get("one_liner") or "", company.stage_label(s.get("stage") or "", x.lang)]
            for i, s in enumerate(x.startups, 1)]
    out.append(x.table([("No", "No"), ("기업명", "Startup"), ("분야", "Field"), ("사업 내용", "Business"), ("투자 단계", "Stage")], rows, 1))
    return "\n".join(out + _see(x, "companies"))


def _see(x: Data, id_: str) -> list[str]:
    line = x.see(id_)
    return ["", line] if line else []


def _schedule(x: Data) -> str:
    rows = []
    for s in x.p.get("stages") or []:
        items = [c.get("text") for c in s.get("checklist") or [] if c.get("text")]
        status = {"todo": ("예정", "Planned"), "doing": ("진행 중", "In progress"), "done": ("완료", "Done"), "hold": ("보류", "On hold")}[
            s.get("status") if s.get("status") in ("doing", "done", "hold") else "todo"]
        if status[1] in ("Planned", "In progress") and x.late(s):
            status = ("지연", "Late")
        rows.append([s.get("name"), x.span(s.get("start"), s.get("due")), ", ".join(items) or s.get("note") or "", status[0 if x.ko else 1]])
    out = [x.table([("단계", "Stage"), ("일정", "Dates"), ("주요 내용", "What was done"), ("진행 상황", "Status")], rows, 1)]
    if not rows:
        out += ["", x.ask("단계·일정 탭에 단계를 넣으면 이 표가 채워짐", "Stages from the Stages & schedule tab fill this table")]
    return "\n".join(out)


def _changes(x: Data) -> str:
    rows = [[k["name"], k["target_s"], k["actual_s"], MARK] for k in x.c["kpis"] if k.get("rate") is not None and k["rate"] < 1 and x.over()]
    rows += [[s.get("name"), x.span(s.get("start"), s.get("due")), x.t("보류", "On hold"), MARK] for s in x.p.get("stages") or [] if s.get("status") == "hold"]
    return "\n".join([
        x.table([("구분", "Item"), ("당초 계획", "As proposed"), ("최종 운영", "As run"), ("변경 사유 및 대체 내용", "Why, and what was done instead")], rows, 2),
        "", x.ask("날짜, 장소, 횟수, 연사, 참여기업까지 제안서와 달라진 것을 빠짐없이 한 줄씩 적기. 달라진 것이 없으면 '변경 사항 없음'으로 적기",
                  "Every difference from the proposal on its own line: dates, places, counts, speakers, startups. If there is none, say so")])


_PLACES = [(r"멘토|mentor", "f_mentoring"), (r"워크숍|교육|workshop|session", "f_workshops"), (r"만족도|설문|satisf|survey", "f_survey"),
           (r"데모데이|demo ?day|네트워킹|network", "f_demo"), (r"부스|전시|방문|booth|visitor", "f_booth"), (r"MVP|시제품|prototype", "f_products"),
           (r"intake|인터뷰", "f_support"), (r"선발|선정|selection", "f_select"), (r"MOU|LOI|PoC|투자|계약|후속|invest|contract|follow", "f_followup"),
           (r"매칭|미팅|상담|matching|meeting", "f_matching")]


def _kpi_place(k: dict) -> str:
    src = str(k.get("source") or "")
    if src.startswith("meetings"):
        return "f_matching"
    if src.startswith(("outcome", "amount")):
        return "f_followup"
    if src.startswith("intake"):
        return "f_support"
    return next((key for rx, key in _PLACES if re.search(rx, str(k.get("name")), re.I)), "")


def _kpi(x: Data) -> str:
    rows, miss, each = [], [], False
    for k in x.c["kpis"]:
        r = k.get("rate")
        if r is None:
            state = MARK if x.over() else x.t("진행 중", "In progress")
        elif r > 1:
            state = x.t("초과 달성", "Exceeded")
        elif r == 1:
            state = x.t("달성", "Achieved")
        else:
            state = x.t("미달", "Not met") if x.over() else x.t("진행 중", "In progress")
            miss.append(k)
        rows.append([k["name"], k["target_s"], k["actual_s"], "" if r is None else f"{r * 100:.0f}%", state, x.ref(_kpi_place(k))])
    for what, ko, en, ok, goal in x.per_startup():
        each = True
        n = x.of(x.n)
        rows.append([x.t(f"{ko} (기업당 {goal})*", f"{en} ({goal} each)*"), n, x.of(ok), f"{ok / x.n * 100:.0f}%" if x.n else "",
                     x.t("달성", "Achieved") if ok >= x.n else x.t("미달", "Not met") if x.over() else x.t("진행 중", "In progress"),
                     x.ref("f_mentoring" if what == "mentoring" else "f_matching")])
    out = [x.table([("과업", "Deliverable"), ("목표", "Target"), ("실적", "Result"), ("달성률", "Rate"), ("상태", "Status"), ("참조", "See")], rows, 2)]
    if each:
        out += ["", x.t("※ * 표시는 기업당 목표로, 목표를 채운 기업 수로 셈", "※ * is a goal per startup, counted as the startups that reached it")]
    if not rows:
        return "\n".join(out + ["", x.ask("성과·KPI 탭에서 지표와 목표를 정하면 이 표가 채워짐", "Set indicators and targets in Results & KPIs to fill this table")])
    done = [r for r in rows if r[4] in (x.t("달성", "Achieved"), x.t("초과 달성", "Exceeded"))]
    out += ["", x.t(f"- 총 {len(rows)}개 과업 중 {len(done)}개 달성", f"- {len(done)} of {len(rows)} deliverables achieved")]
    if x.over():
        out += [x.t(f"- {esc(k['name'])} : 목표 {k['target_s']} 중 {k['actual_s']} 달성. {MARK} 사유와 후속 계획 적기",
                    f"- {esc(k['name'])}: {k['actual_s']} of {k['target_s']}. {MARK} say why, and what follows") for k in miss]
    return "\n".join(out)


def _workshops(x: Data) -> str:
    ev = [e for e in x.events() if e["kind"] == "workshop"]
    rows = [[i, x.span(e["date"], e["end"], True), e["name"], e["place"], e["who"], ""] for i, e in enumerate(ev, 1)]
    out = [x.table([("회차", "No"), ("일자", "Date"), ("주제", "Topic"), ("장소", "Place"), ("연사(소속)", "Speaker"), ("참여 기업", "Startups")], rows, 2)]
    out += ["", x.ask("회차마다 연사(소속)와 참여 기업 수 채우기. 이수 기준이나 선택 과정이 있으면 함께 적기",
                      "Fill in each session's speaker and how many startups came. Say which were optional")]
    return "\n".join(out + _see(x, "outputs"))


def _booth(x: Data) -> str:
    show = next((e for e in x.events() if re.search(r"전시|부스|CES|expo|show|fair", e["name"], re.I) and e["kind"] == "event"), None)
    facts = [[x.t("전시명", "Show"), (show or {}).get("name") or MARK],
             [x.t("전시 기간", "Dates"), x.span(show["date"], show["end"], True) if show else MARK],
             [x.t("장소", "Place"), (show or {}).get("place") or MARK], [x.t("부스 위치 및 규모", "Booth and size"), MARK],
             [x.t("참가기업", "Startups"), x.of(x.n)]]
    cols = COUNTS["booth"]
    figures = [c[0] for c in cols if c[0] not in TYPED]
    rows, some, unnamed = [], False, False
    for i, s in enumerate(x.startups, 1):
        v = x.count("booth", s["key"])
        some = some or any(v.get(k) not in (None, "") for k in figures)
        item = v.get("item") or (s.get("one_liner") if len(s.get("one_liner") or "") <= 30 else "")   # a sentence is no product name
        unnamed = unnamed or not item
        rows.append([i, s["name"], item or "", *(_i(v.get(k)) for k in figures), v.get("note") or ""])
    if some:
        rows.append(["", x.t("합계", "Total"), "", *(_i(sum(_n(x.count("booth", s["key"]).get(k)) for s in x.startups)) for k in figures), ""])
    out = [f"{x.t('□ 전시 개요', '□ The show')}", "", x.table([("구분", "Item"), ("내용", "Details")], facts), "",
           f"{x.t('□ 기업별 부스 운영 실적', '□ Results by startup')}", "",
           x.table([("No", "No"), ("기업명", "Startup")] + [(c[1], c[2]) for c in cols], rows, 1)]
    if unnamed:
        out += ["", x.ask("위의 '기업별 숫자' 표에 전시 품목을 제품 이름으로 짧게 적기", "Name what each startup showed in the table of numbers by startup")]
    if not some:
        out += ["", x.ask("위의 '기업별 숫자' 표에 방문객과 상담 실적 채우기", "Fill in visitors and talks in the table of numbers by startup")]
    return "\n".join(out + _see(x, "press"))


def _mentoring(x: Data) -> str:
    kinds = ("one", "pitch", "expert")
    rows, tot = [], Counter()
    for s in x.startups:
        v = x.count("mentoring", s["key"])
        n = sum(_n(v.get(k)) for k in kinds)
        for k in kinds + ("goal",):
            tot[k] += _n(v.get(k))
        rows.append([s["name"], _i(v.get("goal")), *(_i(v.get(k)) for k in kinds), _i(n) if n else "", v.get("note") or ""])
    n = sum(tot[k] for k in kinds)
    head = [("기업명", "Startup"), ("목표", "Goal"), ("1:1", "One-to-one"), ("피칭", "Pitch"), ("전문가", "Expert"), ("합계", "Total"), ("비고", "Notes")]
    if not n:
        return "\n".join([x.table(head, rows, 1), "", x.ask("위의 '기업별 숫자' 표에 목표와 실제 횟수 채우기. 합계와 달성 기업 수는 앱이 계산함",
                                                            "Fill in goals and sessions in the table of numbers by startup; the app adds them up")]
                         + _see(x, "mentors"))
    rows.append([x.t("합계", "Total"), _i(tot["goal"]) if tot["goal"] else "", *(_i(tot[k]) for k in kinds), _i(n), ""])
    out = [x.t(f"- 참여기업 {x.n}개사에 멘토링 총 {_i(n)}회를 진행함 (1:1 {_i(tot['one'])}회, 피칭 {_i(tot['pitch'])}회, 전문가 {_i(tot['expert'])}회)",
               f"- {_i(n)} sessions for {x.of(x.n)} (one-to-one {_i(tot['one'])}, pitch {_i(tot['pitch'])}, expert {_i(tot['expert'])})")]
    for what, _, _, ok, _ in x.per_startup():
        if what == "mentoring":
            out.append(x.t(f"- 기업당 목표를 채운 기업은 {x.n}개사 중 {ok}개사임", f"- {ok} of {x.of(x.n)} reached their goal"))
    short = [s["name"] for s in x.startups if _n(x.count("mentoring", s["key"]).get("goal")) > sum(_n(x.count("mentoring", s["key"]).get(k)) for k in kinds)]
    out += ["", x.table(head, rows)]
    if short:
        out += [""] + [x.t(f"- {esc(s)} : {MARK} 목표를 못 채운 사유와 대신 지원한 내용 적기", f"- {esc(s)}: {MARK} why the goal was missed and what was done instead") for s in short]
    return "\n".join(out + _see(x, "mentors"))


def _matching(x: Data) -> str:
    if not x.c["matching"]["events"]:
        return "\n".join([x.table([("기업명", "Startup"), ("투자자 미팅", "Investors"), ("비즈니스 미팅", "Corporates"), ("합계", "Total"), ("비고", "Notes")],
                                  [[s["name"], "", "", "", ""] for s in x.startups], 1), "",
                          x.ask("개요 탭에서 비즈매칭 일정을 고르면 기업별 횟수와 만난 곳이 채워짐", "Choose the matching event in Overview to fill in the meetings")])
    met = {s["key"]: x.met(s["key"]) for s in x.startups}
    inv, biz = sum(m["inv"] for m in met.values()), sum(m["biz"] for m in met.values())
    hosts = {h for m in met.values() for h, _ in m["who"]}
    gi, gb = x.goals()
    rows = [[x.t("기업당 목표", "Goal each"), _i(gi) if gi else "-", _i(gb) if gb else "-", _i(gi + gb), ""]] if gi or gb else []
    short = []
    for s in x.startups:
        m = met[s["key"]]
        no = (x.c["matching"]["startups"].get(s["key"]) or {}).get("noshow", 0)
        rows.append([s["name"], m["inv"], m["biz"], m["inv"] + m["biz"], x.t(f"노쇼 {no}건", f"{no} no-show") if no else ""])
        if m["inv"] < gi or m["biz"] < gb or (not gi and not gb and not m["who"]):
            short.append((s["name"], m))
    rows.append([x.t("합계", "Total"), inv, biz, inv + biz, ""])
    out = [f"{x.t('□ 매칭 실적', '□ Meetings held')}", "",
           x.t(f"- 미팅 총 {inv + biz}건을 진행함 (투자자 {inv}건, 비즈니스 {biz}건)", f"- {inv + biz} meetings ({inv} with investors, {biz} with corporates and agencies)"),
           x.t(f"- 투자자와 기업, 기관 {len(hosts)}곳이 참여함", f"- {len(hosts)} investors, corporates and agencies took part"), "",
           x.table([("기업명", "Startup"), ("투자자 미팅", "Investors"), ("비즈니스 미팅", "Corporates"), ("합계", "Total"), ("비고", "Notes")], rows), ""]
    if short:
        out += [x.t(f"- {esc(n)} : 투자자 {m['inv']}건, 비즈니스 {m['biz']}건. {MARK} 사유와 대신 지원한 내용 적기",
                    f"- {esc(n)}: {m['inv']} investors, {m['biz']} corporates. {MARK} why, and what was done instead") for n, m in short] + [""]
    who = [[s["name"], ", ".join(f"{h} ({x.day(d)})" if d else h for h, d in met[s["key"]]["who"] if x.is_investor(h)),
            ", ".join(f"{h} ({x.day(d)})" if d else h for h, d in met[s["key"]]["who"] if not x.is_investor(h))] for s in x.startups]
    out += [f"{x.t('□ 기업별 만난 곳', '□ Whom each startup met')}", "",
            x.table([("기업명", "Startup"), ("투자자 (일자)", "Investors (date)"), ("기업·기관 (일자)", "Corporates and agencies (date)")], who)]
    return "\n".join(out + _see(x, "meetings"))


def _products(x: Data) -> str:
    return "\n".join([x.table([("기업명", "Startup"), ("제작 결과물", "What they made"), ("내용", "About it"), ("자료", "Link")],
                              [[s["name"], "", "", ""] for s in x.startups], 1), "",
                      x.ask("기업마다 이번에 만든 것(MVP, 피치덱, 고객 인터뷰 결과) 채우고 화면이나 제품 사진 넣기",
                            "What each startup made (MVP, pitch deck, interviews), with a screenshot or photo")] + _see(x, "decks"))


def _partners(x: Data) -> str:
    kinds = {"Investor": ("투자자", "Investors"), "Corporate": ("대기업·기업", "Corporates"), "Agency": ("기관", "Agencies"),
             "Mentor": ("멘토", "Mentors"), "": ("기타", "Others")}
    by: dict = {}
    for h in sorted(x.c["matching"].get("partners") or [], key=str.lower):
        t = x.partner_type(h)
        by.setdefault(t if t in kinds else "", []).append(x.name(h))
    rows = [[kinds[k][0 if x.ko else 1], len(by[k]), ", ".join(by[k])] for k in kinds if by.get(k)]
    out = [x.table([("구분", "Type"), ("수", "Count"), ("기관명", "Names")], rows, 2), "",
           x.ask("공간, 콘텐츠, 연사를 도운 협력기관과 한 일 적기", "Who helped with space, content or speakers, and how")]
    return "\n".join(out)


def _calendar(x: Data) -> str:
    ev = x.events()
    if not ev:
        return x.ask("단계·일정 탭에 행사 날짜를 넣으면 달력이 채워짐", "Dates from the Stages & schedule tab fill this calendar")
    days: dict = {}
    for e in ev:
        for k in range((e["end"] - e["date"]).days + 1):
            days.setdefault(e["date"] + timedelta(days=k), []).append(e["name"])
    width = 7 if any(d.weekday() > 4 for d in days) else 5
    names = (_WEEK if x.ko else ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"))[:width]
    out, months = [], sorted({(d.year, d.month) for d in days})
    for y, m in months:
        mondays = sorted({d - timedelta(days=d.weekday()) for d in days if (d.year, d.month) == (y, m)})
        rows = []
        for mon in mondays:
            week = [mon + timedelta(days=k) for k in range(width)]
            rows.append(["<br>".join([x.day(d)] + [esc(n) for n in days.get(d, [])]) if d.month == m else "" for d in week])
        head = f"□ {y}년 {m}월" if x.ko else f"□ {date(y, m, 1):%B %Y}"
        table = "\n".join(["| " + " | ".join(names) + " |", "|" + ":---:|" * width] + ["| " + " | ".join(c or " " for c in r) + " |" for r in rows])
        out += [f"{head}", "", table, ""]
    return "\n".join(out).rstrip()


PHOTOS = re.compile(r"^\[(?:사진|Photos) ?(\d)\]\s*$")


def _photo_name(seen: dict, heading: str) -> str:
    """What a photo block is called in its section: the small heading above it, counted when one heading has two."""
    seen[heading] = seen.get(heading, 0) + 1
    return heading if seen[heading] == 1 else f"{heading} {seen[heading]}"


def photo_blocks(text: str) -> list[tuple[str, int]]:
    """The photo blocks of a section's text: (what each is called, how many photos it has room for)."""
    out, head, seen = [], "", {}
    for line in str(text or "").splitlines():
        m = re.match(r"(?:#+\s*)?□\s*(.+)", line.strip())
        if m:
            head = m[1].strip()
        m = PHOTOS.match(line.strip())
        if m:
            out.append((_photo_name(seen, head), int(m[1])))
    return out


def _sessions(x: Data) -> str:
    ev = x.events()
    if not ev:
        return x.ask("단계·일정 탭이나 부대행사 탭에 행사를 넣으면 행사마다 틀이 만들어짐", "Events from the schedule or Side events each get a block here")
    out, first = [], ev[0]["date"]
    span = (max(e["end"] for e in ev) - first).days + 1
    daily = span <= 45 and sum((e["end"] - e["date"]).days + 1 for e in ev) >= span * .4   # a stay with something most days
    for e in ev:
        tag = f"[Day {(e['date'] - first).days + 1}] " if daily else ""
        out += [f"□ {tag}{x.span(e['date'], e['end'], True)} {esc(e['name'])}", "",
                x.table([("구분", "Item"), ("내용", "Details")],
                        [[x.t("대상", "For"), x.t(f"참여기업 {x.n}개사", x.of(x.n)) if e["kind"] != "side" else e.get("for") or MARK],
                         [x.t("일시", "Time"), f"{x.span(e['date'], e['end'], True)} {e['time']}".strip()],
                         [x.t("장소", "Place"), e["place"] or MARK], [x.t("진행(연사)", "Led by"), e["who"] or MARK],
                         [x.t("세션 소개", "What it was"), MARK],
                         [x.t("주요 성과", "What came of it"), f"{e.get('result') or ''} {MARK}".strip()]]), "",
                x.t("[사진 4]", "[Photos 4]"), ""]
    return "\n".join(out[:-1] + _see(x, "photos"))


def _attendance(x: Data) -> str:
    rows, some = [], False
    for s in x.startups:
        v = x.count("attendance", s["key"])
        came, all_ = _n(v.get("here")) + _n(v.get("online")), _n(v.get("all"))
        some = some or came or all_
        rows.append([s["name"], _i(v.get("all")), _i(v.get("here")), _i(v.get("online")), f"{came / all_ * 100:.0f}%" if all_ else "", v.get("note") or ""])
    out = [x.table([("기업명", "Startup"), ("대상 세션", "Sessions"), ("현장 참석", "In person"), ("온라인 참석", "Online"), ("참석률", "Rate"), ("비고", "Notes")], rows, 1), ""]
    if some:
        out += [x.t(f"- {esc(r[0])} : {MARK} 참석 수가 대상 세션 수보다 많아 숫자 확인", f"- {esc(r[0])}: {MARK} more visits than sessions, check the numbers")
                for r in rows if r[4] and float(r[4][:-1]) > 100]
        low = [r[0] for r in rows if r[4] and float(r[4][:-1]) < 70]
        out += [x.t(f"- {esc(n)} : {MARK} 참여가 적었던 사유와 대신 지원한 내용 적기", f"- {esc(n)}: {MARK} why they came little and what was done for them") for n in low]
        out += [x.t("※ 필수가 아닌 세션은 대상에서 뺌", "※ Optional sessions are not counted")]
    else:
        out.append(x.ask("위의 '기업별 숫자' 표에 대상 세션 수와 참석 횟수 채우기. 필수가 아닌 세션은 빼기",
                         "Fill in sessions and attendance in the table of numbers by startup, leaving out optional ones"))
    return "\n".join(out + _see(x, "attendance"))


def _outputs(x: Data) -> str:
    rows = [[e["name"], x.span(e["date"], e["end"]), "", ""] for e in x.events() if e["kind"] == "workshop"]
    return "\n".join([x.table([("세션", "Session"), ("일자", "Date"), ("산출물", "Output"), ("녹화본", "Recording")], rows, 2), "",
                      x.ask("세션마다 나온 결과물과 녹화본 링크 채우기", "Each session's outputs and the link to its recording")] + _see(x, "outputs"))


def _mentor_fb(x: Data) -> str:
    return "\n".join([x.table([("기업명", "Startup"), ("멘토(소속)", "Mentor"), ("주요 멘토링 내용 및 성과", "What they worked on and what changed")],
                              [[s["name"], "", ""] for s in x.startups], 1), "",
                      x.ask("기업마다 멘토와 주요 내용, 달라진 점 채우기", "Each startup's mentor, what they worked on and what changed")] + _see(x, "mentors"))


def _followup(x: Data) -> str:
    out = []
    if x.c["outcomes"]:
        rows = [[x.name(o.get("startup")), x.name(o.get("partner")), o.get("type_label"), x.day(o.get("date")), ", ".join(
            str(v) for v in (o.get("amount"), o.get("note")) if v)] for o in x.c["outcomes"]]
        by = Counter(o.get("type_label") for o in x.c["outcomes"])
        out += [f"{x.t('□ 후속 협력 현황', '□ Follow-up so far')}", "",
                x.t(f"- 후속 성과 총 {len(rows)}건 ({', '.join(f'{k} {v}건' for k, v in by.items())})", f"- {len(rows)} outcomes ({', '.join(f'{k} {v}' for k, v in by.items())})"), "",
                x.table([("기업명", "Startup"), ("상대", "With"), ("구분", "Type"), ("일자", "Date"), ("내용", "Details")], rows), ""]
    else:
        out += [x.ask("성과·KPI 탭의 성과 기록에 MOU, PoC, 투자 검토를 넣으면 표가 만들어짐", "Outcomes logged in Results & KPIs appear here as a table"), ""]
    out += [f"{x.t('□ 기업별 평가 및 후속 조치', '□ Feedback and next steps by startup')}", "",
            x.table([("기업명", "Startup"), ("평가 강점", "Strengths"), ("보완 필요 사항", "To improve"), ("후속 조치", "Next step")],
                    [[s["name"], "", "", ""] for s in x.startups], 1), "",
            x.ask("투자자와 파트너가 남긴 평가를 기업별로 짧게 채우기", "What investors and partners said, briefly, for each startup")]
    return "\n".join(out + _see(x, "reviews"))


def _survey(x: Data) -> str:
    k = next((k for k in x.c["kpis"] if re.search(r"만족도|satisf", str(k.get("name")), re.I)), None)
    out = [f"{x.t('□ 조사 개요', '□ The survey')}", "",
           x.t(f"- 참여기업 {x.n}개사 중 {MARK} 개사가 응답함 (응답률 %)", f"- {MARK} of {x.of(x.n)} answered (response rate %)"),
           x.t(f"- {MARK} 안 낸 기업에 다시 요청한 날짜와 횟수 적기", f"- {MARK} when and how often those who had not answered were asked again")]
    if k and k.get("actual_s") not in (None, "", "-"):
        out.append(x.t(f"- 전체 만족도 {k['actual_s']} (목표 {k['target_s']})", f"- Overall satisfaction {k['actual_s']} (target {k['target_s']})"))
    out += ["", f"{x.t('□ 문항별 결과', '□ By question')}", "",
            x.table([("문항", "Question"), ("평균", "Average"), ("주요 의견", "What they said")],
                    [[a if x.ko else b, "", ""] for a, b in (("프로그램 전반", "The program overall"), ("매칭과 연결", "Matching and introductions"),
                                                            ("운영과 지원", "Operations and support"), ("추천 의향", "Would recommend"))]),
            "", x.ask("설문 문항에 맞게 고치고 점수와 의견 채우기", "Match the questions to your survey and fill in scores and comments")]
    return "\n".join(out + _see(x, "survey"))


def _demo(x: Data) -> str:
    out = []
    for ev in x.sides():
        rows = [[x.t("일시", "Time"), " ".join(s for s in (x.day(ev.get("date"), True), " ~ ".join(t for t in (ev.get("start"), ev.get("end")) if t)) if s) or MARK],
                [x.t("장소", "Place"), ev.get("venue") or MARK], [x.t("주최", "Hosted by"), ev.get("host") or x.front.get("org") or MARK],
                [x.t("대상", "Audience"), ev.get("audience") or MARK]]
        if ev.get("sponsor"):
            rows.insert(3, [x.t("후원", "Sponsor"), ev["sponsor"]])
        came = sum(1 for g in (ev.get("people") or {}).values() if g.get("came"))
        size = came or ev.get("guests")
        rows.append([x.t("참석 인원" if came else "예상 인원", "Guests present" if came else "Guests expected"), x.t(f"{size}명", f"{size}") if size else MARK])
        out += [f"□ {esc(ev.get('name'))}", "", x.table([("구분", "Item"), ("내용", "Details")], rows), ""]
    if not out:
        return "\n".join([x.table([("구분", "Item"), ("내용", "Details")], [[x.t(a, b), ""] for a, b in (
            ("일시", "Time"), ("장소", "Place"), ("주최", "Hosted by"), ("대상", "Audience"), ("참석 인원", "Guests"))]), "",
            x.ask("부대행사 탭에 행사를 넣으면 이 표와 등록 현황, 진행 내용이 채워짐", "Add the event in Side events to fill this, the guest counts and the run of show")])
    return "\n".join(out).rstrip()


def _demo_guests(x: Data) -> str:
    kinds = [("Investor", "투자자", "Investors"), ("Corporate", "대기업·기업", "Corporates"), ("Agency", "기관", "Agencies"),
             ("Startup", "스타트업", "Startups"), ("", "기타", "Others")]
    # what people type under "type", tried in this order: 투자기관 is an investor, 참여기업 a startup
    said = [("Startup", r"start|스타트업|창업|참가사|참여\s*기업"), ("Investor", r"invest|\bvcs?\b|angel|투자|엔젤|벤처캐피"),
            ("Agency", r"agenc|gov|public|기관|정부|공공|협회|공사|재단"), ("Corporate", r"corp|compan|buyer|대기업|기업|회사|바이어")]
    out = []
    for ev in x.sides():
        people = list((ev.get("people") or {}).values())
        if not people:
            continue
        by = {k: [0, 0, 0] for k, _, _ in kinds}
        for g in people:
            k = next((k for k, pat in said if re.search(pat, str(g.get("type") or ""), re.I)), "")
            by[k][0] += 1
            by[k][1] += g.get("rsvp") == "yes" or bool(g.get("came"))
            by[k][2] += bool(g.get("came"))
        rows = [[ko if x.ko else en, *by[k]] for k, ko, en in kinds if by[k][0]]
        tot = [sum(r[i] for r in rows) for i in (1, 2, 3)]
        out += [f"□ {esc(ev.get('name'))}", "",
                x.t(f"- {tot[0]}명을 초청해 {tot[1]}명이 등록하고 {tot[2]}명이 현장에 참석함", f"- {tot[0]} invited, {tot[1]} registered, {tot[2]} came"), "",
                x.table([("구분", "Type"), ("초청", "Invited"), ("등록", "Registered"), ("현장 참석", "Present")], rows + [[x.t("합계", "Total"), *tot]]), ""]
    if not out:
        return "\n".join([x.table([("구분", "Type"), ("초청", "Invited"), ("등록", "Registered"), ("현장 참석", "Present")], [], 3), "",
                          x.ask("부대행사 탭의 명단과 체크인으로 채워짐. 명단이 없으면 직접 적기", "Filled from the guest list and check-ins in Side events; or type it here")])
    return "\n".join(out[:-1] + _see(x, "guests"))


def _demo_run(x: Data) -> str:
    out = []
    for ev in x.sides():
        rows = [[r.get("time"), r.get("what"), r.get("who")] for r in sorted((ev.get("run") or {}).values(), key=lambda r: r.get("o", 0))]
        if rows:
            out += [f"□ {esc(ev.get('name'))}", "", x.table([("시간", "Time"), ("내용", "What"), ("담당", "Who")], rows), ""]
    if not out:
        out = [x.table([("시간", "Time"), ("내용", "What"), ("담당", "Who")], [], 3), "",
               x.ask("부대행사 탭의 진행표로 채워짐. 없으면 직접 적기", "Filled from the run of show in Side events; or type it here"), ""]
    return "\n".join(out + [x.t("[사진 4]", "[Photos 4]")])


def _awards(x: Data) -> str:
    return "\n".join([x.table([("순위", "Rank"), ("기업명", "Startup"), ("선정 이유", "Why"), ("후속 지원", "Support")], [[i, "", "", ""] for i in (1, 2, 3)]),
                      "", x.ask("심사 기준과 점수, 이어진 지원까지 적기", "The criteria and scores, and the support that followed")])


def _place(x: Data) -> str:
    seen: dict = {}
    for e in x.events():
        if e["place"]:
            seen.setdefault(e["place"], []).append((e["name"], x.span(e["date"], e["end"])))
    rows = [[pl, ", ".join(dict.fromkeys(n for n, _ in v)), ", ".join(dict.fromkeys(d for _, d in v))] for pl, v in seen.items()]
    return "\n".join([x.table([("장소", "Place"), ("용도", "Used for"), ("일자", "Dates")], rows, 2), "",
                      x.ask("시설 내용(좌석 수, 회의실, 장비)과 사진 넣기", "What each place had (seats, rooms, equipment), with a photo"), "", x.t("[사진 2]", "[Photos 2]")])


def _support(x: Data) -> str:
    items, asked = [], sum(1 for v in x.c["intake"].values() if v.get("status") == "done")
    for s in x.p.get("stages") or []:
        if re.search(r"부스|물류|숙소|항공|통역|지원|logistic|booth|support", str(s.get("name")), re.I):
            items += [c.get("text") for c in s.get("checklist") or [] if c.get("text")]
    rows = [[i, "", ""] for i in items] or [[a if x.ko else b, "", ""] for a, b in (("항공·숙소", "Flights and rooms"), ("통역", "Interpreters"), ("물류", "Shipping"))]
    if asked:
        rows.insert(0, [x.t("기업별 수요 인터뷰", "Interviews on what each startup needed"), x.t(f"{asked}개사 완료", f"{asked} done"), x.t("참여기업", "The startups")])
    return "\n".join([x.table([("지원 항목", "Support"), ("내용", "Details"), ("대상", "For")], rows), "",
                      x.ask("항목마다 해 준 일과 대상 기업 채우기", "What was done under each, and for whom")])


def _org(x: Data) -> str:
    o = x.c.get("org") or {}
    rows = [[k if x.ko else e, o.get(f)] for k, e, f in (("기관명", "Name", "name"), ("대표자", "Representative", "ceo"), ("소재지", "Address", "address"),
                                                         ("주요 업종", "Business", "biz_type"), ("연락처", "Contact", "tel")) if str(o.get(f) or "").strip()]
    return "\n".join(([x.table([("구분", "Item"), ("내용", "Details")], rows), ""] if rows else [])
                     + [x.ask("기관 소개, 현지 네트워크, 비슷한 사업을 한 경험을 서너 줄로 적기", "Three or four lines on the organisation, its network and similar programs")])


def _staff(x: Data) -> str:
    p, rows = x.p, []
    owns: dict = {}
    for s in p.get("stages") or []:
        for o in re.split(r"[,/·]", str(s.get("owner") or "")):
            if o.strip():
                owns.setdefault(o.strip(), []).append(str(s.get("name")))
    names = [(str(p.get("pm") or "").strip(), x.t("총괄 PM", "Program manager"))]
    names += [(n.strip(), x.t("운영", "Operations")) for n in re.split(r"[,\n/]", str(p.get("team") or "")) if n.strip()]
    names += [(n, x.t("운영", "Operations")) for n in owns]
    for n, role in names:
        if n and n not in [r[0] for r in rows]:
            rows.append([n, role, ", ".join(owns.get(n, []))])
    return "\n".join([x.table([("이름", "Name"), ("역할", "Role"), ("담당 업무", "Did")], rows, 2), "",
                      x.ask("직책과 담당 업무 확인하고 채우기", "Check titles and fill in who did what")])


def _budget(x: Data) -> str:
    q = x.p.get("quote") or {}
    rows = docgen.budget_rows(x.c)
    if not rows:
        return "\n".join([x.table([("항목", "Item"), ("단위", "Unit"), ("단가", "Unit price"), ("수량", "Qty"), ("금액", "Amount")], [], 3), "",
                          x.ask("견적서에 항목을 넣으면 사업비 표가 채워짐", "Items from the Quote fill this table")])
    cur = q.get("currency") or "KRW"
    unit = docgen.CURRENCY.get(cur, (cur, cur))[0 if x.ko else 1]
    sub, vat, tot = docgen.quote_totals(q)
    items = [[i.get("item") or i.get("cat"), i.get("unit") or "", money(i.get("price"), cur), money(i.get("qty"), "USD"), money(i["amount"], cur)]
             for i in docgen.quote_lines(q)]
    items.append([x.t("소계", "Subtotal"), "", "", "", money(sub, cur)])
    if q.get("vat", True):
        items.append([x.t("부가세 (10%)", "VAT (10%)"), "", "", "", money(vat, cur)])
    items.append([x.t("합계", "Total"), "", "", "", money(tot, cur)])
    # the last two lines add up on their own terms, so the total is not a column sum: keep them apart from the items
    out = [f"{x.t('□ 사업비 내역', '□ Budget')}", "", x.t(f"(단위: {unit})", f"(in {unit})"), "",
           x.table([("항목", "Item"), ("단위", "Unit"), ("단가", "Unit price"), ("수량", "Qty"), ("금액", "Amount")], items)]
    ts = sum(r["spent"] for r in rows)
    if ts:
        tb = sum(r["budget"] for r in rows)
        body = [[r["item"] or r["cat"], money(r["budget"], cur), money(r["spent"], cur), money(r["budget"] - r["spent"], cur), docgen.pct(r["spent"], r["budget"])] for r in rows]
        body.append([x.t("합계", "Total"), money(tb, cur), money(ts, cur), money(tb - ts, cur), docgen.pct(ts, tb)])
        out += ["", f"{x.t('□ 집행 현황', '□ Spending')}", "",
                x.t(f"- 사업비 {money(tb, cur)}{unit} 중 {money(ts, cur)}{unit}을 집행함 (집행률 {docgen.pct(ts, tb)}, 부가세 별도)",
                    f"- {money(ts, cur)} of {money(tb, cur)} {unit} spent ({docgen.pct(ts, tb)}, before VAT)"), "",
                x.table([("항목", "Item"), ("예산", "Budget"), ("집행액", "Spent"), ("잔액", "Left"), ("집행률", "Rate")], body)]
    else:
        out += ["", x.ask("항목별 집행액을 넣으면 집행 현황 표가 만들어짐", "Type what was spent on each item to add a spending table")]
    return "\n".join(out)


def _issues(x: Data) -> str:
    rows, m = [], x.c["matching"]
    no = m["by"].get("No-Show", 0) if m["events"] else 0
    if no and m["total"]:
        part = docgen.share(no, m["total"])
        rows.append([x.t(f"비즈매칭 노쇼 {no}건 발생 (전체의 {part}%)", f"{no} no-shows ({part}% of meetings)"), MARK])
    for s in x.p.get("stages") or []:
        if x.late(s):
            rows.append([x.t(f"{s.get('name')} 일정 지연 (예정 {x.day(s.get('due'))})", f"{s.get('name')} ran late (due {x.day(s.get('due'))})"), MARK])
    return "\n".join([x.table([("문제점", "Issue"), ("개선방안", "Improvement")], rows, 3), "",
                      x.ask("어려웠던 점마다 다음에 어떻게 할지 짝지어 적기", "For each thing that was hard, what to do next time")])


def _next(x: Data) -> str:
    rest = [s for s in x.p.get("stages") or [] if s.get("status") not in ("done",) and _date(s.get("due"))]
    out = [x.t(f"- {esc(s.get('name'))} (당초 {x.full(s.get('due'))}, 아직 끝나지 않음) {MARK}", f"- {esc(s.get('name'))} (was due {x.full(s.get('due'))}, not finished) {MARK}")
           if x.late(s) else x.t(f"- {esc(s.get('name'))} ({x.full(s.get('due'))}) 예정", f"- {esc(s.get('name'))} ({x.full(s.get('due'))})") for s in rest]
    return "\n".join(out + ([""] if out else []) + [x.ask("후속 미팅, 투자 연계, 현지 진출 지원을 언제까지 누가 할지 적기",
                                                         "Follow-up meetings, investor links and market entry support: who, and until when")])


BUILD = {"f_overview": _overview, "f_goals": _goals, "f_select": _select, "f_schedule": _schedule, "f_changes": _changes, "f_kpi": _kpi,
         "f_workshops": _workshops, "f_booth": _booth, "f_mentoring": _mentoring, "f_matching": _matching, "f_products": _products,
         "f_partners": _partners, "f_calendar": _calendar, "f_sessions": _sessions, "f_attendance": _attendance, "f_outputs": _outputs,
         "f_mentor_fb": _mentor_fb, "f_followup": _followup, "f_survey": _survey, "f_demo": _demo, "f_demo_guests": _demo_guests,
         "f_demo_run": _demo_run, "f_awards": _awards, "f_place": _place, "f_support": _support, "f_org": _org, "f_staff": _staff,
         "f_budget": _budget, "f_issues": _issues, "f_next": _next}


def build(key: str, c: dict, data: Data | None = None) -> str:
    """A section's first text, from the program's data alone."""
    return BUILD[key](data or Data(c))


# ---------------------------------------------------------------- the whole report
def heads(text: str, mark: str = "#### ") -> str:
    """A line that starts with □ is a small heading. In the text it is written just so; only the file needs to be told."""
    return re.sub(r"(?m)^□ ?(?=\S)", f"{mark}□ ", text)


def markdown(sections: dict, setup: dict, program: dict, lang: str) -> list[tuple[str, str]]:
    """The report as [(chapter title, its sections in Markdown)], each name and word in the form settled on."""
    w = words(setup, lang)
    out = []
    for ch in plan(setup, program, lang):
        md = []
        for s in ch["sections"]:
            md += [f"### {s['no']}. {esc(s['title'])}", "", heads(rewrite((sections.get(s["key"]) or "").strip() or "-", w)), ""]
        out.append((ch["title"], "\n".join(md)))
    return out


def annex_list(setup: dict, program: dict, lang: str) -> list[list[str]]:
    """The attachments as rows: number, title, the section that calls it."""
    where = {s["key"]: f"{ROMAN[ch['no'] - 1]}-{s['no']}. {s['title']}" for ch in plan(setup, program, lang) for s in ch["sections"]}
    word = "별첨" if lang == "ko" else "Annex"
    return [[f"{word} {i}", a["title"], where.get(CALLED_IN.get(a.get("id"), ""), "")]
            for i, a in enumerate(annexes(setup, template(program), lang), 1)]


# Attachments the program's data can fill by itself
OWN_ANNEXES = ("companies", "meetings", "guests")


def annex_markdown(id_: str, x: Data) -> str:
    """One attachment as a document of its own, or '' when there is nothing to put in it."""
    rows: list = []
    if id_ == "companies":
        head = [("No", "No"), ("기업명", "Startup"), ("대표자", "CEO"), ("분야", "Field"), ("사업 내용", "Business"), ("소재지", "Location"), ("투자 단계", "Stage")]
        rows = [[i, s["name"], s.get("ceo"), docgen.tags_text(s.get("tags"), x.lang), s.get("one_liner"), (s.get("row") or {}).get("Location"),
                 company.stage_label(s.get("stage") or "", x.lang)] for i, s in enumerate(x.startups, 1)]
    elif id_ == "meetings":
        kinds = {"Investor": x.t("투자자", "Investor"), "Corporate": x.t("기업", "Corporate"), "Agency": x.t("기관", "Agency")}
        names = {s["key"]: s["name"] for s in x.startups}
        head = [("No", "No"), ("일자", "Date"), ("기업명", "Startup"), ("만난 곳", "Met"), ("구분", "Type")]
        rows = [[i, x.day(m.get("date"), True), names.get(m.get("key"), m["startup"]), x.name(m["host"]), kinds.get(x.partner_type(m["host"]), "")]
                for i, m in enumerate((m for m in x.meetings() if m.get("key") in names), 1)]
    elif id_ == "guests":
        head = [("No", "No"), ("행사", "Event"), ("이름", "Name"), ("소속", "Organisation"), ("구분", "Type"), ("현장 참석", "Present")]
        rows = [[ev.get("name"), g.get("name"), g.get("org"), g.get("type"), "O" if g.get("came") else ""] for ev in x.sides()
                for g in sorted((ev.get("people") or {}).values(), key=lambda g: str(g.get("name") or ""))]
        rows = [[i, *r] for i, r in enumerate(rows, 1)]
    if not rows:
        return ""
    n = next((i for i, a in enumerate(x.annexes, 1) if a.get("id") == id_), 0)
    name = next((a["title"] for a in x.annexes if a.get("id") == id_), "")
    return f"# {x.t(f'[별첨 {n}]', f'[Annex {n}]') if n else ''} {esc(name)}\n\n".replace("#  ", "# ") + x.table(head, rows) + "\n"


# ---------------------------------------------------------------- the 한글 file
BLUE, DARK, SHADE = "#2B57A5", "#1D1D1F", "#DCE6F5"
HEAD_FONT, TEXT_FONT, TABLE_FONT = "HY헤드라인M", "휴먼명조", "맑은 고딕"
MM = 7200 / 25.4                               # one millimetre in a .hwpx file


def _style():
    """The look of the report that was submitted: 16 pt section titles, □ 14 pt, ◦ 12 pt, small ruled tables, ※ 10 pt."""
    from dataclasses import replace

    from hwpx_automation.markdown import MarkdownStyle
    return replace(
        MarkdownStyle.report(), heading_sizes=(20.0, 18.0, 16.0, 14.0), heading_bold=(True, True, True, True),
        heading_fonts=(HEAD_FONT, HEAD_FONT, TEXT_FONT, TEXT_FONT), heading_numbers=(None, None, None, None),
        heading_indents_mm=(0, 0, 0, 0), heading_space_before_pt=14.0, heading_space_after_pt=4.0, title_look="plain", title_align="center",
        body_size=12.0, body_font=TEXT_FONT, bullet_chars=("◦", "-", "·"), sub_bullet_chars=("◦", "-", "·"), list_first_indent_mm=2.0,
        list_indent_mm=4.0, section_look="plain", table_look="grid", table_size=9.0, table_font=TABLE_FONT, table_header_shading=SHADE,
        table_row_height_mm=6.0, note_size=10.0, note_font=TABLE_FONT, page_margins_mm=(20.0, 20.0, 20.0, 15.0, 10.0, 10.0),
        table_align="auto", list_fit_spacing=5)


def _write(p, text: str, size: float, bold: bool = False, font: str = TEXT_FONT, align: str = "", colour: str = "", before: float = 0,
           after: float = 0, spacing: int = 0):
    """One paragraph with its text and look."""
    p.text = text
    if align:
        p.alignment = align
    docgen._runs(p, size=size, bold=bold, font=font, spacing=spacing or None)
    if colour:
        for r in p.runs:
            r.color = colour
    if before:
        p.spacing_before_pt = before
    if after:
        p.spacing_after_pt = after
    return p


def _box(p, rows: int, cols: int, widths: list, heights_mm: list, width_mm: float = 170):
    """A table in paragraph p, drawn as part of the page: no lines of its own until they are asked for."""
    t = p.add_table(rows, cols, width=round(width_mm * MM))
    t.set_treat_as_char(True)
    t.set_column_widths(widths)
    t.set_row_heights([round(h * MM) for h in heights_mm])
    t.set_borders(line_type="NONE")
    return t


def _cover(doc, front: dict, name: str, ko: bool) -> None:
    title, when = str(front.get("title") or "").strip() or "-", _date(front.get("date")) or date.today()
    first = doc.paragraphs[0]
    first.text = ""
    first.spacing_before_pt = 170
    t = _box(first, 3, 1, [1], [2.6, 46, 2.6])
    for r in (0, 2):
        t.set_cell_shading(r, 0, BLUE)
        _write(t.cell(r, 0).paragraphs[0], " ", 1)
        t.cell(r, 0).set_margins(top=0, bottom=0)
    c = t.cell(1, 0)
    c.vertical_alignment = "CENTER"
    _write(c.paragraphs[0], title, 20 if len(title) < 30 else 17, font=HEAD_FONT, align="CENTER", after=8)
    _write(c.add_paragraph(""), name, 30, bold=True, font=HEAD_FONT, align="CENTER")
    _write(doc.add_paragraph(""), f"{when.year}. {when.month}." if ko else f"{when:%B %Y}", 16, font=HEAD_FONT, align="CENTER", before=210)
    if front.get("org"):
        _write(doc.add_paragraph(""), str(front["org"]), 16, font=HEAD_FONT, align="CENTER", before=14)


def _letter(doc, front: dict, name: str, ko: bool):
    """The letter of submission (제출문), for the offices that ask for one."""
    when = _date(front.get("date")) or date.today()
    top = _write(doc.add_paragraph(""), "제   출   문" if ko else "Letter of Submission", 24, bold=True, font=HEAD_FONT, align="CENTER", before=40)
    top.page_break = True
    if front.get("to"):
        _write(doc.add_paragraph(""), f"{front['to']}  귀하" if ko else f"To: {front['to']}", 15, bold=True, before=54)
    project = str(front.get("project") or front.get("title") or "").strip("「」 ")
    p = _write(doc.add_paragraph(""), f"본 보고서를 「{project}」의 {name}로 제출합니다." if ko else f"We submit this document as the {name.lower()} of {project}.", 14, before=36)
    p.first_line_indent_mm = 5
    _write(doc.add_paragraph(""), f"{when.year}.  {when.month}.  {when.day}." if ko else f"{when.day} {when:%B} {when.year}", 15, align="CENTER", before=150)
    for a, b, v in (("운영기관", "Organisation", front.get("org")), ("대 표 자", "Representative", front.get("ceo"))):
        p = _write(doc.add_paragraph(""), f"{a} : {v or ''}" + ("  (인)" if a == "대 표 자" else "") if ko else f"{b}: {v or ''}", 15, before=14)
        p.indent_left_mm = 72
    return top


def _contents(doc, lines: list[tuple[int, str]], ko: bool):
    """The contents page in its box, every number still 0. Returns (its first paragraph, the paragraph of each line)."""
    top = doc.add_paragraph("")
    top.page_break = True
    big = sum(1 for level, _ in lines if level == 1)
    for size, small, line, gap in ((11, 10, 150, 9), (11, 9.5, 135, 6), (10, 9, 125, 4), (9.5, 8.5, 115, 2)):   # one page, whatever its length
        tall = 26 + (big * (size * line / 100 + gap) + (len(lines) - big) * small * line / 100) * .3528 * 1.12
        if tall < 232:
            break
    t = _box(top, 1, 1, [1], [tall])
    t.set_borders(line_type="SOLID", border_width_mm=0.4, color=DARK)
    c = t.cell(0, 0)
    c.vertical_alignment = "TOP"
    c.set_margins(left=round(9 * MM), right=round(9 * MM), top=round(7 * MM), bottom=round(6 * MM))
    _write(c.paragraphs[0], "목      차" if ko else "Contents", 18, bold=True, font=TABLE_FONT, align="CENTER", after=6)
    out = []
    for level, text in lines:
        p = _write(c.add_paragraph(""), f"{text}\t0", size if level == 1 else small, bold=level == 1, font=TABLE_FONT)
        doc.styles.apply_paragraph_format(paragraph=p, alignment="LEFT", line_spacing=line, indent_left_mm=0 if level == 1 else 6,
                                          spacing_before_pt=gap if level == 1 else 0,
                                          tab_stops=[{"pos_mm": 152, "type": "RIGHT", "leader": "DASH"}])
        for tab in p.element.iter(f"{{{p.element.nsmap['hp']}}}tab"):   # the dotted line, as 한글 writes it in its own contents
            tab.attrib.update({"width": "30000", "leader": "3", "type": "2"})
        out.append(p)
    return top, out


def _bar(doc, number: str, text: str):
    """A chapter's title: its numeral white on blue, the title in a box beside it. It opens a new page."""
    p = doc.add_paragraph("")
    p.page_break = True
    p.spacing_after_pt = 6
    wide = min(154.0, max(60.0, 14 + sum(7.0 if ord(c) > 0x2E80 else 3.7 for c in text)))
    t = _box(p, 1, 3, [13, 2, wide], [11], 15 + wide)
    for c, (v, colour, font) in enumerate(((number, "#FFFFFF", "Times New Roman"), ("", DARK, HEAD_FONT), (text, DARK, HEAD_FONT))):
        t.cell(0, c).vertical_alignment = "CENTER"
        _write(t.cell(0, c).paragraphs[0], v, 17, bold=c == 0, font=font, align="LEFT" if c else "CENTER", colour=colour)
    t.set_cell_shading(0, 0, BLUE)
    for c in ("A1", "C1"):
        t.set_borders(c, line_type="SOLID", border_width_mm=0.4, color=DARK)
    t.cell(0, 2).set_margins(left=round(4 * MM))
    return p


def _photo_table(doc, p, n: int, name: str, ko: bool, pictures: list) -> None:
    """Photos two in a row, all the same size, each with a line for its caption. Without a picture the place is marked."""
    p.text = ""
    n = max(1, n)
    rows = (n + 1) // 2
    t = p.add_table(1 + rows * 2, 2, width=round(168 * MM))
    t.set_row_heights([round(6 * MM)] + [round(h * MM) for _ in range(rows) for h in (50, 6)])
    t.merge_cells(0, 0, 0, 1)
    _write(t.cell(0, 0).paragraphs[0], name or ("현장 사진" if ko else "Photos"), 9, bold=True, font=TABLE_FONT, align="CENTER")
    t.set_cell_shading(0, 0, SHADE)
    for i in range(rows * 2):
        cell, cap = t.cell(1 + i // 2 * 2, i % 2), t.cell(2 + i // 2 * 2, i % 2)
        cell.vertical_alignment = "CENTER"
        q = cell.paragraphs[0]
        q.alignment = "CENTER"
        if i < len(pictures):
            data, text = pictures[i]
            q.add_picture(doc.media.add_image(data, "jpg"), width=round(82 * MM), height=round(48 * MM), treat_as_char=True)
            _write(cap.paragraphs[0], text, 9, font=TABLE_FONT, align="CENTER")
        elif i < n:
            _write(q, f"{MARK} " + (f"사진 {i + 1}" if ko else f"Photo {i + 1}"), 9, font=TABLE_FONT, align="CENTER")
    t.page_split = "TABLE"


def _lines_in(text: str, width_mm: float, size: float) -> int:
    """How many lines a text takes at a width, near enough to give its row the room."""
    em, n = size * .3528, 0
    for part in text.split("\n"):
        x, k = 0.0, 1
        for w in re.findall(r"\S+\s*", part):
            long = sum(1.0 if ord(c) > 0x2E80 else .32 if c in " .,:;()'|ijl" else .58 for c in w) * em
            if x and x + long > width_mm:
                k, x = k + 1, 0.0
            while long > width_mm:
                k, long = k + 1, long - width_mm
            x += long
        n += k
    return max(1, n)


def _tables(doc, tables: list, size: float = 9.0) -> None:
    """The tables of the text: short cells in the middle, amounts to the right, rows as tall as what is in them."""
    cells = [p for t in tables for r in t.rows for c in r.cells for p in c.paragraphs]
    if cells:
        doc.styles.apply_paragraph_format(paragraphs=cells, line_spacing=130)
    for t in tables:
        grid = [list(r.cells) for r in t.rows]
        head = [c.text.strip() for c in grid[0]]
        if head[:5] in (list(_WEEK[:5]), ["Mon", "Tue", "Wed", "Thu", "Fri"]):
            t.equalize_column_widths()
        elif t.column_count == 2 and head in (["구분", "내용"], ["Item", "Details"]):
            t.set_column_widths([1, 4])
        for col in range(t.column_count):
            body = [row[col] for row in grid[1:] if col < len(row)]
            values = [c.text.strip() for c in body if c.text.strip()]
            if not values or t.column_count == 2 and col == 1:
                continue
            amounts = all(re.fullmatch(r"-?[\d,.]+", v) for v in values) and any("," in v for v in values)
            short = all(_lines_in(v, 34, size) == 1 for v in values)
            if amounts or short:
                for c in body:
                    for p in c.paragraphs:
                        p.alignment = "RIGHT" if amounts else "CENTER"
        widths, heights = [w / MM for w in t.column_widths], []
        for row in grid:
            n = max((_lines_in(c.text, widths[i] - 3.8, size) for i, c in enumerate(row) if i < len(widths)), default=1)
            heights.append(max(round(6 * MM), round((n * size * 1.3 * .3528 + 1.6) * MM)))
        t.set_row_heights(heights)


def to_hwpx(sections: dict, setup: dict, program: dict, front: dict, lang: str = "ko", pictures: dict | None = None) -> tuple[bytes, list[str]]:
    """The report as a 한글 file: cover, letter if asked for, contents with the real page numbers, a new page for each chapter,
    and the list of attachments. `pictures`: {(section key, photo_blocks name): [(jpeg bytes, caption)]}. Returns the file and
    whatever the open check found (nothing when it is fine)."""
    from hwpx_automation.markdown import append_markdown, from_markdown

    from reportcheck import places, tidy_tables
    ko, style = lang == "ko", _style()
    name = str(front.get("doc_name") or "").strip() or ("최종보고서" if ko else "Final Report")
    chapters, outline = markdown(sections, setup, program, lang), plan(setup, program, lang)
    attached = annex_list(setup, program, lang)
    doc = from_markdown("-", style=style)
    _cover(doc, front, name, ko)
    plain_pages = [doc.paragraphs[0]]          # the pages without a page number
    if front.get("letter"):
        plain_pages.append(_letter(doc, front, name, ko))
    lines = []
    for ch in outline:
        lines += [(1, f"{ROMAN[ch['no'] - 1]}. {ch['title']}")] + [(2, f"{s['no']}. {s['title']}") for s in ch["sections"]]
    if attached:
        lines.append((1, "별첨 목록" if ko else "Annexes"))
    top, listed = _contents(doc, lines, ko)
    plain_pages.append(top)
    anchors, starts, n_front = [], {}, len(doc.paragraphs)
    for ch, (text, md) in zip(outline, chapters):
        anchors.append(_bar(doc, ROMAN[ch["no"] - 1], text))
        at = len(doc.paragraphs)
        append_markdown(doc, md, style=style)
        found = {p.text.strip(): p for p in reversed(doc.paragraphs[at:]) if re.match(r"\d{1,2}\. ", p.text)}
        for s in ch["sections"]:
            anchors.append(found.get(f"{s['no']}. {s['title']}"))
            if anchors[-1] is not None:
                starts[id(anchors[-1].element)] = s["key"]
    if attached:
        at = len(doc.paragraphs)
        append_markdown(doc, "\n".join([f"### {'별첨 목록' if ko else 'Annexes'}", "", md_table(
            ["번호", "별첨", "본문 위치"] if ko else ["No", "Annex", "Called in"], attached, blank=" "), "",
            "※ 별첨은 번호마다 파일 하나로 따로 제출함" if ko else "※ Each annex is a file of its own"]), style=style)
        doc.paragraphs[at].page_break = True
        anchors.append(doc.paragraphs[at])
    doc.page.add_number_restart(doc.paragraphs[n_front], number=1)
    for p in plain_pages:
        doc.page.add_page_hiding(p, footer=True, page_num=True)
    section, heading, seen, text_tables, points = "", "", {}, [], []
    for p in list(doc.paragraphs[n_front:]):
        text = p.text.strip()
        if id(p.element) in starts:
            section, heading, seen = starts[id(p.element)], "", {}
        elif text.startswith("□"):
            heading = text[1:].strip()
        m = PHOTOS.match(text)
        if m:
            _photo_table(doc, p, int(m[1]), heading, ko, (pictures or {}).get((section, _photo_name(seen, heading)), []))
        elif p.tables:
            text_tables += [t for t in p.tables if t.row_count > 1]
        elif text and not text.startswith(("□", "※")) and not re.match(r"\d{1,2}\. ", text):
            points.append(p)
    _tables(doc, text_tables)
    if points:
        doc.styles.apply_paragraph_format(paragraphs=points, line_spacing=180)
    tidy_tables(doc, every=True)
    issues: list[str] = []
    try:                                       # the page each heading is printed on
        _, numbers, why = places(doc)
        body = {id(p.element): i for i, p in enumerate(p for s in doc.sections for p in s.paragraphs)}
        for line, anchor in zip(listed, anchors):
            if numbers and anchor is not None:
                line.replace_range(len(line.text) - 1, len(line.text), str(numbers[body[id(anchor.element)]]))
        if why:
            issues.append(f"contents: {why}")
    except Exception as e:  # noqa: BLE001 - a file without page numbers is still a file
        issues.append(f"contents: {e}")
    data = doc.to_bytes()
    return data, issues + docgen._open_check(data)


def annex_hwpx(md: str) -> tuple[bytes, list[str]]:
    """One attachment (annex_markdown) as a 한글 file in the same look."""
    from hwpx_automation.markdown import from_markdown

    from reportcheck import tidy_tables
    doc = from_markdown(md, style=_style())
    _tables(doc, [t for t in doc.tables.all if t.row_count > 1])
    tidy_tables(doc, every=True)
    data = doc.to_bytes()
    return data, docgen._open_check(data)
