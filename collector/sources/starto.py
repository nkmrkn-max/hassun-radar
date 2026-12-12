"""STARTO ENTERTAINMENT 公式サイト（starto.jp）から取得する。

- ニュース一覧（HTML）
- 出演スケジュール（公式ページが内部で読み込んでいる公開 JSON。ページに表示される内容と同じ）
- 公演情報一覧（HTML）
ログインが必要なページ（ファンクラブ会員ページ）には一切アクセスしない。
"""
from __future__ import annotations

import html
import re
import urllib.parse
from datetime import datetime, timedelta

from ..extract import JST
from ..http import fetch_json, fetch_text

BASE = "https://starto.jp"


def _abs(url: str) -> str:
    url = url.strip()
    return urllib.parse.urljoin(BASE, url)


def _clean_url(url: str) -> str:
    """閲覧トラッキング用の ima= パラメータを除いて重複判定しやすくする"""
    parts = urllib.parse.urlsplit(url)
    q = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query) if k not in ("ima",)]
    return urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(q)))


def _strip_tags(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", s))).strip()


def _artist_query(code: str) -> str:
    return urllib.parse.urlencode([("tag", code), ("list[]", code), ("artist", code)])


def _parse_dotdate(s: str) -> datetime | None:
    m = re.match(r"(\d{4})[./](\d{1,2})[./](\d{1,2})", s.strip())
    if not m:
        return None
    return datetime(int(m[1]), int(m[2]), int(m[3]), tzinfo=JST)


# ---------------------------------------------------------------- ニュース
NEWS_RX = re.compile(
    r'c-date">([^<]+)</span>.*?c-tag --(\w+)">.*?<a href="([^"]+)"[^>]*class="c-news__ttl-inner".*?c-ttl-2">(.*?)</span>\s*<!--',
    re.S,
)


def fetch_news(src: dict, talent: dict) -> list[dict]:
    url = f"{BASE}/s/p/news/list?{_artist_query(src['artist_code'])}"
    page = fetch_text(url)
    items = []
    for date_s, tag, href, title_html in NEWS_RX.findall(page):
        title = _strip_tags(title_html)
        link = _clean_url(_abs(href))
        pub = _parse_dotdate(date_s)
        items.append(
            {
                "key": f"starto_news:{link}",
                "title": title,
                "url": link,
                "published": pub.isoformat() if pub else None,
                "source_category": tag.lower(),
                # 公式サイト側で「なにわ男子」に絞り込んだ一覧なので、グループ関連として扱う
                "artist_names": [talent["group"]],
                "detail_url": link if link.startswith(BASE + "/s/p/") else None,
            }
        )
    if not items and "c-news" not in page:
        raise ValueError("ニュース一覧の形式が変わった可能性があります（0件）")
    return items


# ---------------------------------------------------------------- スケジュール
TAG_RX = re.compile(r'"str_code":\s*"(\d+)",\s*"str_artiname":\s*"([^"]*)",\s*"category":\s*"([^"]*)"')


def fetch_media(src: dict, talent: dict, now: datetime | None = None) -> list[dict]:
    now = now or datetime.now(JST)
    group = src["artist_code"]
    self_code = talent.get("starto", {}).get("self_artist_code")
    months = []
    y, m = now.year, now.month
    for _ in range(int(src.get("months_ahead", 2)) + 1):
        months.append(f"{y}{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    items = []
    for dy in months:
        q = urllib.parse.urlencode([("dy", dy), ("list[]", group), ("rw", "3000")])
        data = fetch_json(f"{BASE}/s/p/api/list/media?{q}")
        if not isinstance(data, dict) or "items" not in data:
            raise ValueError("スケジュールJSONの形式が変わった可能性があります")
        for it in data["items"]:
            tags = TAG_RX.findall(it.get("tags_display") or "")
            codes = {c for c, _, _ in tags}
            # なにわ男子 or 大橋和也 or なにわ男子メンバー（category=グループコード）だけ残す
            if not (group in codes or self_code in codes or any(cat == group for _, _, cat in tags)):
                continue
            names = [n for c, n, cat in tags if c in (group, self_code) or cat == group]
            date_base = it.get("date_base") or ""
            tm = re.match(r"(\d{1,2}):(\d{2})", it.get("time") or "")
            try:
                d = datetime.strptime(date_base, "%Y/%m/%d").replace(tzinfo=JST)
            except ValueError:
                continue
            all_day = tm is None
            if tm:
                h, mi = int(tm[1]), int(tm[2])
                d = d + timedelta(hours=h, minutes=mi)  # 25:00 のような深夜表記にも対応
            caption = (it.get("caption") or "").strip()
            official = _clean_url(_abs(it.get("link") or "/s/p/media/list"))
            related = _abs(caption) if caption else None
            pub = None
            try:
                pub = datetime.strptime(it.get("date_show") or "", "%Y/%m/%d").replace(tzinfo=JST).isoformat()
            except ValueError:
                pass
            notes = " ".join(x for x in (it.get("comment1"), it.get("comment2"), it.get("comment3")) if x)
            items.append(
                {
                    "key": f"starto_media:{it.get('code')}:{date_base}",
                    "title": _strip_tags(it.get("name") or ""),
                    "url": official,
                    "related_url": related,
                    "published": pub,
                    "event_start": d.isoformat(),
                    "all_day": all_day,
                    "time_text": (it.get("time") or "").strip(),
                    "source_category": it.get("catecode") or "",
                    "artist_names": names,
                    "summary": _strip_tags(notes),
                    "detail_url": related if (related and related.startswith(BASE + "/s/p/live/")) else None,
                }
            )
    return items


# ---------------------------------------------------------------- 公演
LIVE_RX = re.compile(
    r'href="(/s/p/live/\d+)[^"]*" class="c-cs_card".*?c-date">\s*([^<]+?)\s*</span>.*?c-tag --(\w+)".*?c-ttl-2">(.*?)</div>(.*?)</a>',
    re.S,
)


def fetch_live(src: dict, talent: dict) -> list[dict]:
    group = src["artist_code"]
    items = []
    for ct in ("concert", "stage", "event"):
        q = urllib.parse.urlencode([("ct", ct), ("list[]", group), ("artist", group)])
        page = fetch_text(f"{BASE}/s/p/live?{q}")
        for href, date_s, tag, title_html, rest in LIVE_RX.findall(page):
            cast = _strip_tags(rest)
            title = _strip_tags(title_html)
            dates = re.findall(r"\d{4}\.\d{1,2}\.\d{1,2}", date_s)
            start = _parse_dotdate(dates[0]) if dates else None
            end = _parse_dotdate(dates[-1]) if dates else None
            link = BASE + href
            names = [n for n in (talent["group"], talent["display_name"]) if n in cast + title]
            if not names:
                continue
            items.append(
                {
                    "key": f"starto_live:{href}",
                    "title": title,
                    "url": link,
                    "published": None,
                    "event_start": start.isoformat() if start else None,
                    "event_end": (end + timedelta(hours=23, minutes=59)).isoformat() if end else None,
                    "all_day": True,
                    "source_category": tag.lower(),
                    "artist_names": names,
                    "summary": cast[:200],
                    "detail_url": link + "?tab=ticket",
                }
            )
    return items
