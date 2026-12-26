"""python tools/check_hours.py: does hours.py read what people write about the time they can come?
The event has three days, 6 to 8 January 2027 (Wednesday to Friday), 9:00 to 17:00 with lunch from 12 to 13."""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import hours  # noqa: E402

DAYS = [date(2027, 1, 6), date(2027, 1, 7), date(2027, 1, 8)]
FULL = "0 1 2"
# text -> days, from-until, blocked ("day from-until", day - for all of them). None: a person has to read it
READS = {
    "종일": FULL, "전일 참석": FULL, "가능": FULL, "참석 가능": FULL, "상관없음": FULL, "all day": FULL, "Any time": FULL,
    "오후만": f"{FULL} | 13:00-", "오전만 가능": f"{FULL} | -12:00", "오전": f"{FULL} | -12:00", "PM only": f"{FULL} | 13:00-",
    "10시 이후": f"{FULL} | 10:00-", "10시~": f"{FULL} | 10:00-", "10:30부터": f"{FULL} | 10:30-", "after 10am": f"{FULL} | 10:00-",
    "from 10:00": f"{FULL} | 10:00-", "10시 반 이후": f"{FULL} | 10:30-", "2시 이후": f"{FULL} | 14:00-", "오후 2시 이후 가능": f"{FULL} | 14:00-",
    "8시 이후": FULL, "정오 이후": f"{FULL} | 12:00-", "오후부터 가능": f"{FULL} | 13:00-",
    "15시까지": f"{FULL} | -15:00", "3시 전까지": f"{FULL} | -15:00", "~15:00": f"{FULL} | -15:00", "until 3pm": f"{FULL} | -15:00",
    "14:00~17:00": f"{FULL} | 14:00-", "14:00-16:00": f"{FULL} | 14:00-16:00", "오후 2시~5시": f"{FULL} | 14:00-", "오후 2시~4시": f"{FULL} | 14:00-16:00",
    "10~12시": f"{FULL} | 10:00-12:00", "오후 2~4시": f"{FULL} | 14:00-16:00", "2-4pm": f"{FULL} | 14:00-16:00", "10-2pm": f"{FULL} | 10:00-14:00",
    "10시부터 15시까지": f"{FULL} | 10:00-15:00", "오전 10시 ~ 오후 3시": f"{FULL} | 10:00-15:00", "10시 이후, 15시까지": f"{FULL} | 10:00-15:00",
    "from 10 am to 3 pm": f"{FULL} | 10:00-15:00", "from 10:00 until 15:00": f"{FULL} | 10:00-15:00",
    "오전, 16시 이후": f"{FULL} | - | - 12:00-16:00", "12시 이전, 15시 이후": f"{FULL} | - | - 12:00-15:00",
    "오전 불가": f"{FULL} | 12:00-", "13시~14시 불가": f"{FULL} | - | - 13:00-14:00", "오전 불가, 오후 가능": f"{FULL} | 13:00-",
    "불참": "", "참석 불가": "", "not available": "", "못 옴": "",
    "둘째 날 불참": "0 2", "2일차 불참": "0 2", "7일 불참": "0 2", "7일은 불참": "0 2", "1/7 제외": "0 2", "7일 빼고 전부 가능": "0 2",
    "all days except day 2": "0 2", "not on Jan 7": "0 2", "마지막 날 불가": "0 1", "목요일 불참": "0 2",
    "첫째 날만": "0", "첫날만 참석": "0", "6일만 가능": "0", "1월 6일만": "0", "2027-01-06": "0", "Day 1 only": "0", "1/6(수)": "0", "수요일(1/6)만": "0",
    "1/6, 1/7": "0 1", "6, 7일": "0 1", "6일, 7일": "0 1", "6~7일": "0 1", "1/6~1/7": "0 1", "1~2일차": "0 1", "6일부터 7일까지": "0 1",
    "7일부터": "1 2", "1/7~": "1 2", "7일까지": "0 1", "양일": FULL, "6일 7일": "0 1", "from Jan 7": "1 2",
    "1/7 오전": "1 | -12:00", "7일 오후만": "1 | 13:00-", "둘째 날 14:00~16:00": "1 | 14:00-16:00", "14:00~16:00 (1/7)": "1 | 14:00-16:00",
    "6일 오후, 7일 종일": "0 1 | - | 0 09:00-13:00", "6일 오후 / 7일 오전": "0 1 | - | 0 09:00-13:00; 1 12:00-17:00",
    "6일은 오전만, 7일은 종일, 8일은 오후만": f"{FULL} | - | 0 12:00-17:00; 2 09:00-13:00", "6일 참석, 7일 오전만": "0 1 | - | 1 12:00-17:00",
    "둘째 날 오후 불참": f"{FULL} | - | 1 13:00-17:00", "둘째 날 오후 2시 이후 불가": f"{FULL} | - | 1 14:00-17:00",
    "10시 이후, 7일 불참": "0 2 | 10:00-", "7일 불참, 나머지 종일": None,
    "추후 확정": None, "점심시간 전후로만": None, "미정": None, "10시": None, "1/7 10시": None, "7일은 오후만": None, "7일 15시까지": None,
    "6일, 7일 오전만": None, "하루만": None, "1시간만": None, "9일 오전": None, "1/9": None, "월요일": None, "1/7(수)": None, "5일차": None,
    "첫날 11시쯤 도착 예정": None, "가능하면 오전": None, "25시 이후": None, "담당자에게 문의": None, "maybe afternoon": None, "": None, "15시~14시": None,
    "오후 불참 가능성 있음": None, "6일만 오후": None,
}


def clock(m) -> str:
    return "" if m is None else f"{m // 60:02d}:{m % 60:02d}"


def shown(r) -> str | None:
    if r is None:
        return None
    parts = [" ".join(map(str, r["days"])), f"{clock(r['from'])}-{clock(r['until'])}",
             "; ".join(f"{'-' if d is None else d} {clock(a)}-{clock(b)}" for d, a, b in r["blocked"])]
    while len(parts) > 1 and parts[-1] in ("", "-"):
        parts.pop()
    return " | ".join(parts)


bad = [(t, want, got) for t, want in READS.items() if (got := shown(hours.read(t, DAYS, 540, 1020, (720, 780)))) != want]
for t, want, got in bad:
    print(f"{t!r}: wanted {want!r}, got {got!r}")
print(f"{len(READS) - len(bad)} of {len(READS)} texts read as they should be")
sys.exit(bool(bad))
