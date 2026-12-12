"""重複判定。

1. 同じ情報源・同じURL/IDは同一扱い（キーが一致）
2. 報道記事は、媒体が違っても見出しがほぼ同じなら1件にまとめ、他媒体は「関連記事」として残す
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import datetime, timedelta


def item_id(key: str) -> str:
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


def norm_title(t: str) -> str:
    t = unicodedata.normalize("NFKC", t).lower()
    t = re.sub(r"[\s　]+", "", t)
    t = re.sub(r"[!-/:-@\[-`{-~、。「」『』【】・…〜～♪☆★♡❤️✨]+", "", t)
    return t


def _bigrams(s: str) -> set[str]:
    return {s[i : i + 2] for i in range(len(s) - 1)} if len(s) > 1 else {s}


def similarity(a: str, b: str) -> float:
    ga, gb = _bigrams(norm_title(a)), _bigrams(norm_title(b))
    if not ga or not gb:
        return 0.0
    return len(ga & gb) / len(ga | gb)


def find_similar_press(item: dict, existing: list[dict], threshold: float = 0.5) -> dict | None:
    """報道記事の中から、ほぼ同じ見出しの記事を探す（前後3日以内）"""
    if item.get("reliability") != "press":
        return None
    try:
        t0 = datetime.fromisoformat(item["published"]) if item.get("published") else None
    except ValueError:
        t0 = None
    best, best_s = None, threshold
    for ex in existing:
        if ex.get("reliability") != "press" or ex["id"] == item["id"]:
            continue
        if t0 and ex.get("published"):
            if abs(datetime.fromisoformat(ex["published"]) - t0) > timedelta(days=3):
                continue
        s = similarity(item["title"], ex["title"])
        if s >= best_s:
            best, best_s = ex, s
    return best
