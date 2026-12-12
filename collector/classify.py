"""カテゴリ分類・関連度・重要度の判定（ルールベース。無料・外部API不要）"""
from __future__ import annotations

import re
from datetime import datetime, timedelta

from .extract import JST

CATEGORIES = {
    "ticket": "チケット",
    "apply": "応募・観覧募集",
    "campaign": "キャンペーン・CM",
    "live": "ライブ",
    "stage": "舞台",
    "movie": "映画",
    "event": "イベント",
    "tv": "テレビ",
    "radio": "ラジオ",
    "magazine": "雑誌",
    "web": "WEB",
    "release": "リリース",
    "goods": "グッズ",
    "youtube": "YouTube",
    "stream": "配信",
    "fanclub": "ファンクラブ",
    "news": "ニュース",
    "other": "その他",
}

# 公式サイトのカテゴリ → このアプリのカテゴリ
STARTO_CATE = {
    "tv": "tv",
    "radio": "radio",
    "magazine": "magazine",
    "web": "web",
    "release": "release",
    "concert": "live",
    "stage": "stage",
    "event": "event",
    "ticket": "ticket",
    "movie": "movie",
    "cm": "campaign",
    "shop": "goods",
    "fanclub": "fanclub",
    "media": "tv",
    "information": "news",
    "blog": "web",
    "birthday": "other",
}

KEYWORD_RULES: list[tuple[str, re.Pattern]] = [
    ("apply", re.compile(r"観覧(募集|者募集)|観覧応募|応募(受付|開始|方法)|プレゼント|抽選で|募集")),
    ("ticket", re.compile(r"チケット|先行(受付|抽選|販売)|一般(発売|販売)|プレイガイド|当日券|リセール")),
    ("campaign", re.compile(r"キャンペーン|CM|コラボ|ノベルティ|アンバサダー|イメージキャラクター")),
    ("stream", re.compile(r"生配信|ライブ配信|インスタライブ|生放送|プレミア公開|LIVE配信")),
    ("goods", re.compile(r"グッズ|写真販売|新写真|ファミクラストア|オンラインストア")),
    ("magazine", re.compile(r"表紙|誌面|号|グラビア|雑誌")),
    ("movie", re.compile(r"映画|主演作|公開決定|舞台挨拶|劇場")),
    ("stage", re.compile(r"舞台|ミュージカル|上演")),
    ("live", re.compile(r"ライブ|コンサート|ツアー|DOME|ドーム|アリーナ")),
    ("release", re.compile(r"シングル|アルバム|Blu-ray|DVD|発売決定|リリース|MV")),
    ("radio", re.compile(r"ラジオ|ラジ[!！]|放送局")),
    ("tv", re.compile(r"テレビ|TV|放送|番組|出演")),
    ("event", re.compile(r"イベント|握手|ハイタッチ|フェス|会見")),
    ("fanclub", re.compile(r"ファンクラブ|FC|会員限定|ファミリークラブ")),
]

ACTION_WORDS = re.compile(r"応募|募集|先行|抽選|締切|〆切|観覧|プレゼント|当選|受付|予約|発売")
BIG_WORDS = re.compile(r"決定|解禁|初|主演|単独|発表|緊急|速報|出演|開催")


def classify_text(text: str, default: str = "news") -> str:
    for cat, rx in KEYWORD_RULES:
        if rx.search(text):
            return cat
    return default


def relevance(text: str, talent: dict, artist_names: list[str] | None = None) -> str:
    """self=本人, group=なにわ男子, member=他メンバーのみ, none=無関係"""
    names = artist_names or []
    if talent["display_name"] in names or any(k in text for k in talent["keywords_self"]):
        return "self"
    if talent["group"] in names or any(k in text for k in talent["keywords_group"]):
        return "group"
    if names:
        return "member"
    return "none"


def importance(item: dict, now: datetime | None = None) -> int:
    """1〜5 の重要度。5=見逃し厳禁"""
    now = now or datetime.now(JST)
    base = {
        "ticket": 4, "apply": 4, "campaign": 3, "live": 3, "stage": 3, "movie": 3,
        "event": 3, "release": 3, "stream": 3, "fanclub": 3, "tv": 2, "radio": 2,
        "magazine": 2, "web": 2, "goods": 2, "youtube": 2, "news": 2, "other": 1,
    }.get(item.get("category", "other"), 1)
    text = item.get("title", "") + " " + item.get("summary", "")
    score = base
    rel = item.get("relevance")
    if rel == "self":
        score += 1
    elif rel == "member":
        score -= 1
    has_action = bool(ACTION_WORDS.search(text))
    if has_action:
        score += 1
    if item.get("reliability") == "press" and not has_action:
        score -= 1  # 報道記事（インタビュー等）は公式より一段下げる
    if rel == "self" and BIG_WORDS.search(text) and item.get("reliability") == "official":
        score += 1
    # 1週間以内に締切がある
    for dl in item.get("deadlines", []):
        t = dl.get("end") or dl.get("start")
        if not t:
            continue
        dt = datetime.fromisoformat(t)
        if now <= dt <= now + timedelta(days=7):
            score += 1
            break
    if item.get("reliability") == "unverified":
        score -= 1
    # 出演・掲載の予定そのものは「今日の出演」まとめで知らせるので、単発通知の対象（4以上）にしない
    if item.get("category") in ("tv", "radio", "magazine", "web", "youtube") and not has_action:
        score = min(score, 3)
    return max(1, min(5, score))
