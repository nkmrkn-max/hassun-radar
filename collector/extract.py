"""本文から「受付開始・締切・発売日時」などを抜き出す。

日本語の告知文によくある書き方に対応する：
  12月1日(月)12:00～12月10日(水)23:59
  11/30(月)12:00～12/6(日)23:00
  2026.12.12 15:00 発売
  2026年12月20日(日)23:59まで
年が書かれていない場合は、基準日（取得日・掲載日）から近い年を推定する。
推定できないもの・あいまいなものは出力しない（捏造しない方針）。
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

JST = timezone(timedelta(hours=9))

_WEEK = r"(?:\s*[（(]\s*[月火水木金土日祝・/]+\s*[)）])?"
_TIME = r"(?:\s*(?P<h>\d{1,2})\s*(?:[:：]\s*(?P<mi>\d{2})|時\s*(?:(?P<mi2>\d{1,2})\s*分)?))?"
# 年あり（2026年12月1日 / 2026/12/1 / 2026.12.1）
_DATE_Y = re.compile(
    r"(?<![\d,.])(?P<y>20\d{2})\s*[年/.\-]\s*(?P<m>\d{1,2})\s*[月/.\-]\s*(?P<d>\d{1,2})\s*日?" + _WEEK + _TIME
)
# 年なし（12月1日 / 12/1）
_DATE_N = re.compile(
    r"(?<![\d,./])(?P<m>\d{1,2})\s*(?:月\s*(?P<d1>\d{1,2})\s*日|/\s*(?P<d2>\d{1,2})(?![\d/号]))" + _WEEK + _TIME
)
# 範囲の後ろ側で「10日」「23:59」だけ書かれる場合
_DAY_ONLY = re.compile(r"(?P<d>\d{1,2})\s*日" + _WEEK + _TIME)
_TIME_ONLY = re.compile(r"(?P<h>\d{1,2})\s*[:：]\s*(?P<mi>\d{2})")

_RANGE_SEP = re.compile(r"^\s*(?:[～〜~\-－–—―ー]|から|より)\s*$")

KIND_RULES = [
    ("result", re.compile(r"当落|当選発表|抽選結果|結果発表|当選者発表")),
    ("payment", re.compile(r"入金|支払|お支払い|決済期限")),
    ("order", re.compile(r"注文|オンラインストア|通販")),
    ("apply", re.compile(r"受付|申込|申し込み|応募|エントリー|抽選|先行|募集|締切|〆切|しめきり|締め切り|予約")),
    ("sale", re.compile(r"発売|販売|一般")),
]
NON_DEADLINE = re.compile(r"発送|お届け|放送|公演日|開演|開場|配信日|公開日|上映")
DEADLINE_HINT = re.compile(
    r"受付|申込|申し込み|応募|エントリー|抽選|先行|募集|締切|〆切|しめきり|締め切り|発売|販売|当落|当選|入金|予約|観覧|プレゼント|キャンペーン"
)


@dataclass
class _Mention:
    start: int
    end: int
    dt: datetime
    has_year: bool
    has_time: bool


def _norm(text: str) -> str:
    return unicodedata.normalize("NFKC", text)


def _build(y: int, m: int, d: int, h: str | None, mi: str | None) -> tuple[datetime, bool] | None:
    try:
        hour = int(h) if h is not None else 0
        minute = int(mi) if mi else 0
        extra = timedelta()
        if hour == 24:
            hour, extra = 0, timedelta(days=1)
        if hour > 24 or minute > 59:
            return None
        return datetime(y, m, d, hour, minute, tzinfo=JST) + extra, h is not None
    except ValueError:
        return None


def _infer_year(m: int, d: int, ref: datetime) -> int:
    y = ref.year
    try:
        cand = datetime(y, m, d, tzinfo=JST)
    except ValueError:
        return y
    if cand < ref - timedelta(days=180):
        return y + 1
    if cand > ref + timedelta(days=300):
        return y - 1
    return y


def _mentions(line: str, ref: datetime) -> list[_Mention]:
    found: list[_Mention] = []
    taken: list[tuple[int, int]] = []
    for mt in _DATE_Y.finditer(line):
        r = _build(int(mt["y"]), int(mt["m"]), int(mt["d"]), mt["h"], mt["mi"] or mt["mi2"])
        if r:
            found.append(_Mention(mt.start(), mt.end(), r[0], True, r[1]))
            taken.append(mt.span())
    for mt in _DATE_N.finditer(line):
        if any(a <= mt.start() < b for a, b in taken):
            continue
        m = int(mt["m"])
        d = int(mt["d1"] or mt["d2"])
        if not (1 <= m <= 12 and 1 <= d <= 31):
            continue
        r = _build(_infer_year(m, d, ref), m, d, mt["h"], mt["mi"] or mt["mi2"])
        if r:
            found.append(_Mention(mt.start(), mt.end(), r[0], False, r[1]))
    found.sort(key=lambda x: x.start)
    return found


def _range_end_short(line: str, pos: int, start: datetime) -> tuple[datetime, int] | None:
    """「12月1日～10日」「12/1 10:00～23:59」のような省略形の終わり側"""
    rest = line[pos:]
    msep = re.match(r"\s*[～〜~\-－–—―ー]\s*", rest)
    if not msep:
        return None
    p = msep.end()
    md = _DAY_ONLY.match(rest, p)
    if md:
        r = _build(start.year, start.month, int(md["d"]), md["h"], md["mi"] or md["mi2"])
        if r:
            dt = r[0] if r[1] else r[0].replace(hour=23, minute=59)
            if dt < start:
                dt = dt.replace(month=start.month % 12 + 1, year=start.year + (start.month == 12))
            return dt, pos + md.end()
    mt = _TIME_ONLY.match(rest, p)
    if mt:
        r = _build(start.year, start.month, start.day, mt["h"], mt["mi"])
        if r:
            return r[0], pos + mt.end()
    return None


def _kind(text: str) -> str:
    for kind, rx in KIND_RULES:
        if rx.search(text):
            return kind
    return "other"


_ONSALE = re.compile(r"^(好評)?(発売中|販売中|一般発売中)$")
_TARGET = re.compile(r"【([^】]{1,30})】")
_VENDOR = re.compile(r"■\s*([^\s■]{2,20})")
_URL = re.compile(r"https?://[^\s<>\"']+")


def _details_after(lines: list[str], idx: int, ref: datetime) -> dict:
    """発売日時の行の後ろにある「【大阪公演】」「■チケットぴあ」「購入URL」を拾う"""
    info: dict = {}
    for ln in lines[idx + 1: idx + 9]:
        if not ln or _mentions(ln, ref) or _ONSALE.match(ln) or "お問い合わせ" in ln or "注意" in ln:
            break
        if "target" not in info and (m := _TARGET.search(ln)):
            info["target"] = m.group(1)
        elif "vendor" not in info and (m := _VENDOR.search(ln)):
            info["vendor"] = m.group(1)
        elif "url" not in info and (m := _URL.search(ln)) and "/help" not in m.group(0):
            info["url"] = m.group(0)
    return info


def _ticket_type_before(lines: list[str], idx: int) -> str:
    """直前の見出し（例：一般チケット(プレイガイド)）"""
    for ln in reversed(lines[max(0, idx - 12): idx]):
        if ln.startswith("■") or "http" in ln:
            continue
        if "チケット" in ln and len(ln) <= 30:
            return ln.strip("【】 ")
    return ""


def extract_deadlines(text: str, ref: datetime | None = None) -> list[dict]:
    """告知文から日時情報を抜き出す。

    戻り値: [{"kind": "apply|order|sale|result|payment|other", "label": 文脈, "start": ISO|None, "end": ISO|None,
             （あれば）"onsale": True, "target": "大阪公演", "vendor": "チケットぴあ", "url": 購入ページ, "ticket_type": "一般チケット(プレイガイド)"}]
    """
    ref = ref or datetime.now(JST)
    text = _norm(text or "")
    # 「昼12:00」「午後3時」などを 24時間表記に
    text = re.sub(r"(?:午前|朝|昼|正午)\s*(?=\d)", "", text)
    text = re.sub(r"(?:午後|夜)\s*(\d{1,2})(?=\s*[:：時])", lambda m: str(int(m[1]) + 12 if int(m[1]) < 12 else int(m[1])), text)
    lines = [ln.strip() for ln in re.split(r"[\n。]", text)]
    lines = [ln for ln in lines if ln]
    results: list[dict] = []
    prev = ""
    for idx, line in enumerate(lines):
        ctx = (prev + " " + line) if prev else line
        found: list[dict] = []
        # 「発売中」だけの行（日時の代わりに状態が書かれている）
        if _ONSALE.match(line):
            found.append({"kind": "sale", "label": ctx[:80], "start": None, "end": None, "onsale": True})
        ms = _mentions(line, ref)
        line_hint = DEADLINE_HINT.search(line)
        usable = bool(line_hint) or (not NON_DEADLINE.search(line) and DEADLINE_HINT.search(prev or ""))
        if ms and usable:
            i = 0
            while i < len(ms):
                a = ms[i]
                start = end = None
                # 範囲（A～B）
                if i + 1 < len(ms) and _RANGE_SEP.match(line[a.end:ms[i + 1].start]):
                    b = ms[i + 1]
                    bdt = b.dt
                    if not b.has_year and bdt < a.dt:
                        bdt = bdt.replace(year=bdt.year + 1)
                    start, end = a.dt, bdt
                    if not b.has_time:
                        end = end.replace(hour=23, minute=59)
                    i += 2
                else:
                    short = _range_end_short(line, a.end, a.dt)
                    if short:
                        start, end = a.dt, short[0]
                        i += 1
                    else:
                        after = line[a.end:a.end + 8]
                        before = line[max(0, a.start - 6):a.start]
                        if re.search(r"まで|締切|〆切|しめきり|締め切り|迄", after + before):
                            end = a.dt if a.has_time else a.dt.replace(hour=23, minute=59)
                        else:
                            start = a.dt
                        i += 1
                kind = _kind(line) if line_hint else _kind(ctx)
                found.append(
                    {
                        "kind": kind,
                        "label": ctx[:80],
                        "start": start.isoformat() if start else None,
                        "end": end.isoformat() if end else None,
                    }
                )
        if found:
            extra = _details_after(lines, idx, ref)
            ttype = _ticket_type_before(lines, idx)
            # 「発売中」は、どこで何が発売中か分かるとき（チケットページ）だけ採用する
            found = [r for r in found if not r.get("onsale") or extra]
            for r in found:
                if r["kind"] == "sale" and (extra or r.get("onsale")):
                    r.update(extra)
                    if ttype:
                        r["ticket_type"] = ttype
            results.extend(found)
        prev = line if len(line) <= 40 else ""
    # 重複除去
    uniq, seen = [], set()
    for r in results:
        key = (r["kind"], r["start"], r["end"], r.get("target"), r.get("onsale"))
        if key not in seen:
            seen.add(key)
            uniq.append(r)
    return uniq


def html_to_text(html: str) -> str:
    """HTML から本文テキストだけをざっくり取り出す"""
    import html as htmllib

    s = re.sub(r"(?is)<(script|style|noscript|header|footer|nav)\b.*?</\1>", " ", html)
    s = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</div>|</h\d>|</tr>", "\n", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = htmllib.unescape(s)
    s = re.sub(r"[ \t　]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n", s)
    return s.strip()
