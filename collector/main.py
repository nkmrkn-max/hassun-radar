"""はっすんレーダー 情報収集の本体。

使い方:
    python -m collector.main                 # 収集して docs/data/ に保存
    python -m collector.main --no-detail     # 詳細ページを読みに行かない（速い）
    python -m collector.main --talent ohashi # 対象タレント（config/talents/*.json）
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import traceback
from datetime import datetime, timedelta
from pathlib import Path

from .classify import CATEGORIES, STARTO_CATE, classify_text, importance, relevance
from .dedupe import find_similar_press, item_id
from .extract import JST, extract_deadlines, html_to_text
from .http import fetch_text
from .sources import feeds, starto

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "docs" / "data"
STATE_DIR = ROOT / "state"

FETCHERS = {
    "starto_news": starto.fetch_news,
    "starto_media": starto.fetch_media,
    "starto_live": starto.fetch_live,
    "google_news": feeds.fetch_google_news,
    "youtube": feeds.fetch_youtube,
}

RELIABILITY_LABEL = {"official": "公式", "press": "報道", "unverified": "未確認"}
MAX_DETAIL_PER_RUN = 15
DETAIL_REFRESH = timedelta(hours=24)
TICKET_REFRESH = timedelta(hours=3)  # チケット情報は「発売中」などに変わりやすいので短め
KEEP_DAYS = 45
MAX_ERRORS = 300


def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def now_jst() -> datetime:
    return datetime.now(JST).replace(microsecond=0)


def decide_category(raw: dict, src_type: str) -> str:
    text = raw["title"] + " " + raw.get("summary", "")
    kw = classify_text(text, default="")
    if src_type.startswith("starto"):
        cat = STARTO_CATE.get(raw.get("source_category", ""), "news")
        # 公式カテゴリより具体的な内容（チケット・応募・グッズ等）があれば優先
        if kw in ("ticket", "apply", "goods", "campaign", "stream") and cat not in ("tv", "radio", "magazine"):
            return kw
        if cat == "news" and kw:
            return kw
        return cat
    if src_type == "youtube":
        return "stream" if kw == "stream" else "youtube"
    return kw or "news"


def fetch_detail(url: str) -> str:
    page = fetch_text(url)
    m = re.search(r"(?is)<main\b.*?</main>", page)
    return html_to_text(m.group(0) if m else page)


def _parse(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def is_stale(item: dict, now: datetime) -> bool:
    """古くなった情報を判定（イベント終了・締切終了から一定期間経過）"""
    limit = now - timedelta(days=KEEP_DAYS)
    times = [_parse(item.get(k)) for k in ("event_end", "event_start", "published", "first_seen")]
    times += [_parse(d.get("end") or d.get("start")) for d in item.get("deadlines", [])]
    latest = max((t for t in times if t), default=None)
    return latest is not None and latest < limit


def run(talent_id: str = "ohashi", use_detail: bool = True) -> dict:
    now = now_jst()
    talent = load_json(ROOT / "config" / "talents" / f"{talent_id}.json", None)
    if talent is None:
        raise SystemExit(f"config/talents/{talent_id}.json がありません")

    items_path = DATA_DIR / "items.json"
    old_items: dict[str, dict] = {it["id"]: it for it in load_json(items_path, {"items": []})["items"]}
    errors: list[dict] = load_json(DATA_DIR / "errors.json", {"errors": []})["errors"]
    detail_cache: dict = load_json(STATE_DIR / "detail_cache.json", {})
    source_status = []
    new_ids: list[str] = []
    detail_budget = MAX_DETAIL_PER_RUN if use_detail else 0

    def log_error(source_id: str, message: str, kind: str = "fetch") -> None:
        errors.append({"at": now.isoformat(), "source": source_id, "kind": kind, "message": message[:500]})
        print(f"[ERROR] {source_id}: {message}", file=sys.stderr)

    seen_ids: set[str] = set()
    for src in talent["sources"]:
        t0 = time.monotonic()
        status = {"id": src["id"], "name": src["name"], "reliability": src["reliability"], "ok": False, "count": 0}
        fetcher = FETCHERS.get(src["type"])
        if not fetcher:
            log_error(src["id"], f"未対応の情報源タイプ: {src['type']}", "config")
            source_status.append(status)
            continue
        try:
            raws = fetcher(src, talent)
        except Exception as e:  # noqa: BLE001
            log_error(src["id"], f"{type(e).__name__}: {e}")
            traceback.print_exc()
            status["error"] = str(e)[:200]
            source_status.append(status)
            continue

        kept = 0
        for raw in raws:
            text = raw["title"] + " " + raw.get("summary", "")
            rel = relevance(text, talent, raw.get("artist_names"))
            if rel == "none":
                continue  # 無関係な記事は捨てる
            iid = item_id(raw["key"])
            if iid in seen_ids:
                continue
            seen_ids.add(iid)
            prev = old_items.get(iid)
            item = {
                "id": iid,
                "title": raw["title"],
                "url": raw["url"],
                "related_url": raw.get("related_url"),
                "source_id": src["id"],
                "source_name": raw.get("publisher") or src["name"],
                "reliability": src["reliability"],
                "category": decide_category(raw, src["type"]),
                "relevance": rel,
                "artist_names": raw.get("artist_names", []),
                "summary": raw.get("summary", ""),
                "published": raw.get("published"),
                "event_start": raw.get("event_start"),
                "event_end": raw.get("event_end"),
                "all_day": raw.get("all_day", False),
                "time_text": raw.get("time_text", ""),
                "first_seen": prev["first_seen"] if prev else now.isoformat(),
                "last_seen": now.isoformat(),
                "also": prev.get("also", []) if prev else [],
            }
            ref = _parse(raw.get("published")) or now
            deadlines = extract_deadlines(raw["title"] + "\n" + raw.get("summary", ""), ref)

            # 詳細ページ（公式サイト内のみ）から受付期間などを抜き出す
            durl = raw.get("detail_url")
            if durl and "/s/p/live/" in durl:
                # 公演ページはタブ（グッズ/チケット）が違っても中身は同じ1ページなので、1つにまとめる
                durl = durl.split("?")[0].strip() + "?tab=ticket"
            if durl:
                cache = detail_cache.get(durl)
                event_end = _parse(item["event_end"] or item["event_start"])
                refresh = TICKET_REFRESH if "tab=ticket" in durl else DETAIL_REFRESH
                need = cache is None or (
                    now - datetime.fromisoformat(cache["fetched_at"]) > refresh
                    and (event_end is None or event_end > now)
                )
                if need and detail_budget > 0:
                    detail_budget -= 1
                    try:
                        body = fetch_detail(durl)
                        cache = {
                            "fetched_at": now.isoformat(),
                            "deadlines": extract_deadlines(body, ref),
                            "summary": body[:400],
                        }
                        detail_cache[durl] = cache
                    except Exception as e:  # noqa: BLE001
                        log_error(src["id"], f"詳細ページ取得失敗 {durl}: {e}", "detail")
                if cache:
                    deadlines += cache["deadlines"]
            uniq = {}
            for d in deadlines:
                uniq[(d["kind"], d["start"], d["end"], d.get("target"), d.get("onsale"))] = d
            item["deadlines"] = sorted(uniq.values(), key=lambda d: d["end"] or d["start"] or "0")

            # 報道の重複まとめ
            if not prev:
                dup = find_similar_press(item, list(old_items.values()))
                if dup:
                    if not any(a["url"] == item["url"] for a in dup.get("also", [])):
                        dup.setdefault("also", []).append({"title": item["title"], "url": item["url"], "source_name": item["source_name"]})
                    continue
            if not prev and not is_stale(item, now):
                new_ids.append(iid)
            item["importance"] = importance(item, now)
            old_items[iid] = item
            kept += 1
        status.update(ok=True, count=kept, fetched=len(raws), elapsed_sec=round(time.monotonic() - t0, 1))
        source_status.append(status)
        if raws == [] and src["type"].startswith("starto"):
            log_error(src["id"], "取得件数が0件でした（ページ構造の変更か、情報が無い可能性）", "warning")

    # 重要度は締切が近づくと変わるので毎回計算し直す。古い情報は削除
    final = []
    for it in old_items.values():
        if is_stale(it, now):
            continue
        it["importance"] = importance(it, now)
        final.append(it)
    final.sort(key=lambda x: x.get("first_seen", ""), reverse=True)

    for url, c in list(detail_cache.items()):
        if now - datetime.fromisoformat(c["fetched_at"]) > timedelta(days=KEEP_DAYS):
            del detail_cache[url]

    meta = {
        "app_name": talent["app_name"],
        "talent": {k: talent[k] for k in ("id", "display_name", "nickname", "group")},
        "generated_at": now.isoformat(),
        "sources": source_status,
        "categories": CATEGORIES,
        "reliability_labels": RELIABILITY_LABEL,
        "counts": {"total": len(final), "new": len(new_ids)},
        "unavailable_sources": UNAVAILABLE,
    }
    save_json(items_path, {"generated_at": now.isoformat(), "items": final})
    save_json(DATA_DIR / "meta.json", meta)
    save_json(DATA_DIR / "errors.json", {"errors": errors[-MAX_ERRORS:]})
    save_json(STATE_DIR / "detail_cache.json", detail_cache)
    save_json(STATE_DIR / "last_new_ids.json", {"at": now.isoformat(), "ids": new_ids})
    print(f"完了: {len(final)}件（新着 {len(new_ids)}件） 情報源 {sum(s['ok'] for s in source_status)}/{len(source_status)} 成功")
    return {"new_ids": new_ids, "items": final, "meta": meta}


# 自動取得していない（できない）情報源と、その理由・代替手段。画面にも表示する
UNAVAILABLE = [
    {"name": "X（旧Twitter）", "reason": "無料で使える公式APIが実質なく、ログインなしの自動取得は利用規約で禁止", "alternative": "公式アカウントの通知をONにする／気になる投稿をアプリの「手動追加」で登録"},
    {"name": "Instagram", "reason": "公式APIは自分のビジネスアカウント用のみ。他人の投稿の自動取得は規約違反", "alternative": "アプリの通知機能／手動追加"},
    {"name": "TikTok", "reason": "研究用API以外に公開APIがなく、自動取得は規約違反", "alternative": "アプリの通知機能／手動追加"},
    {"name": "ファンクラブ（FAMILY CLUB）", "reason": "会員ログインが必要。アクセス制限の回避・ログイン情報の預かりはしない方針", "alternative": "FCからのお知らせメールを自分で確認（第5段階でメール転送による取り込みを検討）"},
    {"name": "テレビ番組表サイト", "reason": "多くが自動取得を規約で禁止。公式スケジュールで代替", "alternative": "STARTO公式スケジュール（TV・ラジオ・雑誌）を取得済み"},
    {"name": "レーベル公式（STORM LABELS）", "reason": "現在の開発環境からは未接続（今後追加予定）", "alternative": "STARTO公式のリリース情報で代替"},
]


def main() -> None:
    ap = argparse.ArgumentParser(description="はっすんレーダー 情報収集")
    ap.add_argument("--talent", default="ohashi")
    ap.add_argument("--no-detail", action="store_true", help="詳細ページを取得しない")
    args = ap.parse_args()
    run(args.talent, use_detail=not args.no_detail)


if __name__ == "__main__":
    main()
