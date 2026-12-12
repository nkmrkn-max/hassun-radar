"""RSS / Atom フィードからの取得（Googleニュース、YouTube公式チャンネル）"""
from __future__ import annotations

import re
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import parsedate_to_datetime

from ..extract import JST, html_to_text
from ..http import fetch_text


def _iso(dt: datetime | None) -> str | None:
    return dt.astimezone(JST).isoformat() if dt else None


def fetch_google_news(src: dict, talent: dict) -> list[dict]:
    """Googleニュースの検索RSS（無料・登録不要）。報道記事として扱う"""
    q = urllib.parse.quote(src["query"])
    url = f"https://news.google.com/rss/search?q={q}&hl=ja&gl=JP&ceid=JP:ja"
    root = ET.fromstring(fetch_text(url))
    items = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        publisher = (it.findtext("source") or "").strip()
        # 「記事タイトル - 媒体名」の媒体名部分を外す
        if publisher and title.endswith(" - " + publisher):
            title = title[: -len(" - " + publisher)].strip()
        link = (it.findtext("link") or "").strip()
        pub = None
        try:
            pub = parsedate_to_datetime(it.findtext("pubDate") or "")
        except (TypeError, ValueError):
            pass
        src_el = it.find("source")
        publisher_url = src_el.get("url") if src_el is not None else None
        items.append(
            {
                "key": f"gnews:{link}",
                "title": title,
                "url": link,
                "published": _iso(pub),
                "publisher": publisher,
                "publisher_url": publisher_url,
                "source_category": "",
                "artist_names": [],
                "summary": "",
            }
        )
    return items


ATOM = "{http://www.w3.org/2005/Atom}"
YT = "{http://www.youtube.com/xml/schemas/2015}"
MEDIA = "{http://search.yahoo.com/mrss/}"


def fetch_youtube(src: dict, talent: dict) -> list[dict]:
    """YouTube チャンネルの公開RSS（APIキー不要）"""
    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={src['channel_id']}"
    # YouTube のRSSは一時的に 5xx を返すことがあるため、間隔を空けて多めに再試行する
    root = ET.fromstring(fetch_text(url, retries=4))
    items = []
    for e in root.findall(f"{ATOM}entry"):
        vid = e.findtext(f"{YT}videoId") or ""
        title = (e.findtext(f"{ATOM}title") or "").strip()
        link_el = e.find(f"{ATOM}link")
        link = link_el.get("href") if link_el is not None else f"https://www.youtube.com/watch?v={vid}"
        pub = e.findtext(f"{ATOM}published")
        desc = ""
        grp = e.find(f"{MEDIA}group")
        if grp is not None:
            desc = grp.findtext(f"{MEDIA}description") or ""
        items.append(
            {
                "key": f"youtube:{vid}",
                "title": title,
                "url": link,
                "published": _iso(datetime.fromisoformat(pub)) if pub else None,
                "source_category": "youtube",
                "artist_names": [talent["group"]],
                "summary": re.sub(r"\s+", " ", html_to_text(desc))[:200],
                "is_short": "/shorts/" in link,
            }
        )
    return items
