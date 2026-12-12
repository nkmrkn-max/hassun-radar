"""LINE Messaging API で通知する。

必要な設定（GitHub の Secrets に登録。コードやファイルには書かない）:
    LINE_CHANNEL_ACCESS_TOKEN  … LINE公式アカウントのチャネルアクセストークン（長期）
    LINE_TO                    … 通知先のユーザーID（U から始まる文字列）
    APP_URL（任意）            … アプリのURL。メッセージの末尾に付ける

設定が無い場合は「送信せずに内容を表示するだけ（ドライラン）」で動く。

無料プランは月200通まで。1回の送信（push）で1通と数えるため、
新着とリマインドを1つのメッセージにまとめ、1日・1か月の上限も設けている。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta

from .extract import JST
from .main import DATA_DIR, ROOT, STATE_DIR, load_json, save_json

API = "https://api.line.me/v2/bot/message"
KIND_LABEL = {"apply": "受付", "order": "注文受付", "sale": "発売", "result": "当落発表", "payment": "入金", "other": "日時"}
WEEK = "月火水木金土日"


def fmt(dt: datetime) -> str:
    return f"{dt.month}/{dt.day}({WEEK[dt.weekday()]}){dt:%H:%M}"


def _post(path: str, body: dict, token: str) -> None:
    req = urllib.request.Request(
        f"{API}/{path}",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as res:
        res.read()


def collect_reminders(items: list[dict], hours: list[int], sent: dict, now: datetime) -> list[tuple[datetime, str, dict, str]]:
    """締切・発売が近いものを集める。同じ日時の締切が複数の記事に載っていても1回だけ"""
    out = {}
    for it in items:
        if it.get("importance", 0) < 3 or it.get("relevance") not in ("self", "group"):
            continue
        for d in it.get("deadlines", []):
            if d.get("end"):
                target, what = datetime.fromisoformat(d["end"]), "締切"
            elif d.get("start"):
                target, what = datetime.fromisoformat(d["start"]), "開始"
            else:
                continue
            left = target - now
            if left <= timedelta(0):
                continue
            dkey = f"{d['kind']}|{d.get('start')}|{d.get('end')}"
            for h in sorted(hours):
                if left <= timedelta(hours=h):
                    rkey = f"{dkey}|{h}"
                    if rkey not in sent and dkey not in out:
                        out[dkey] = (target, what, it, rkey, d)
                    break
    rows = sorted(out.values(), key=lambda x: x[0])
    return [(t, w, it, rk + "\t" + json.dumps(d, ensure_ascii=False)) for t, w, it, rk, d in rows]


def todays_appearances(items: list[dict], now: datetime) -> list[dict]:
    """今日の出演・掲載予定（本人・グループ）"""
    out, seen = [], set()
    for it in items:
        if not it.get("event_start") or it.get("relevance") not in ("self", "group"):
            continue
        if it.get("category") not in ("tv", "radio", "magazine", "web", "movie", "stage", "live", "event", "release"):
            continue
        st = datetime.fromisoformat(it["event_start"])
        if st.date() != now.date() or (it["title"], it["event_start"]) in seen:
            continue
        seen.add((it["title"], it["event_start"]))
        out.append(it)
    return sorted(out, key=lambda x: x["event_start"])


def build_message(new_items: list[dict], reminders: list, now: datetime, app_url: str, today: list[dict] | None = None, app_name: str = "今日も、はっすん。") -> str:
    lines = [f"【{app_name}】"]
    if today:
        lines.append("")
        lines.append(f"📺 今日（{now.month}/{now.day}）の出演・掲載")
        for it in today[:12]:
            t = it.get("time_text") or ("" if it.get("all_day") else datetime.fromisoformat(it["event_start"]).strftime("%H:%M"))
            mark = "★" if it.get("relevance") == "self" else "・"
            lines.append(f"{mark}{t} {it['title'][:50]}".replace("  ", " "))
        if len(today) > 12:
            lines.append(f"ほか{len(today) - 12}件")
    if reminders:
        lines.append("")
        lines.append("⏰ もうすぐ締切・発売")
        for target, what, it, payload in reminders[:6]:
            d = json.loads(payload.split("\t", 1)[1])
            left = target - now
            left_s = f"あと{int(left.total_seconds() // 3600)}時間" if left < timedelta(days=2) else f"あと{left.days}日"
            where = "・".join(x for x in (d.get("target"), d.get("vendor")) if x)
            lines.append(f"・{KIND_LABEL.get(d['kind'], '日時')}{what} {fmt(target)}（{left_s}）{' ' + where if where else ''}")
            lines.append(f"  {it['title'][:60]}")
            lines.append(f"  {d.get('url') or it['url']}")
    if new_items:
        lines.append("")
        lines.append("🆕 新着の重要情報")
        for it in new_items[:6]:
            tag = {"official": "公式", "press": "報道"}.get(it["reliability"], "未確認")
            lines.append(f"・[{tag}] {it['title'][:70]}")
            lines.append(f"  {it['url']}")
        if len(new_items) > 6:
            lines.append(f"ほか{len(new_items) - 6}件")
    lines.append("")
    lines.append("※日時は自動抽出です。申し込み前に必ず情報元で確認してください。")
    if app_url:
        lines.append(app_url)
    return "\n".join(lines)[:4800]


def run(talent_id: str = "ohashi", dry_run: bool = False) -> None:
    now = datetime.now(JST).replace(microsecond=0)
    talent = load_json(ROOT / "config" / "talents" / f"{talent_id}.json", {})
    conf = talent.get("notify", {})
    items = load_json(DATA_DIR / "items.json", {"items": []})["items"]
    state_path = STATE_DIR / "notify_state.json"
    first_time = not state_path.exists()
    st = load_json(state_path, {"sent_new": [], "reminders": {}, "daily": {}, "monthly": {}})

    token = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "").strip()
    to = os.environ.get("LINE_TO", "").strip()
    app_url = os.environ.get("APP_URL", "").strip()
    if not (token and to):
        dry_run = True

    sent_new = set(st["sent_new"])
    min_imp = int(conf.get("min_importance", 4))
    new_items = [
        it for it in items
        if it["id"] not in sent_new and it.get("importance", 0) >= min_imp
        and datetime.fromisoformat(it["first_seen"]) > now - timedelta(days=3)
    ]
    reminders = collect_reminders(items, conf.get("reminder_hours", [72, 24, 3]), st["reminders"], now)
    # 朝（6〜11時）の最初の実行で「今日の出演」をまとめて送る
    today_key = now.strftime("%Y-%m-%d")
    today = []
    if conf.get("daily_digest", True) and 6 <= now.hour < 11 and st.get("digest_sent") != today_key:
        today = todays_appearances(items, now)

    if first_time:
        # 初回は過去分を一気に送らないよう「送信済み」として記録するだけ
        print("初回実行: 既存の情報を送信済みとして記録します（通知はしません）")
        new_items = []
        sent_new.update(it["id"] for it in items)

    def commit(mark_sent: bool) -> None:
        if mark_sent:
            sent_new.update(it["id"] for it in new_items)
            for _, _, _, payload in reminders:
                rkey = payload.split("\t", 1)[0]
                st["reminders"][rkey] = now.isoformat()
            if today:
                st["digest_sent"] = today_key
        st["sent_new"] = list(sent_new)[-3000:]
        cutoff = (now - timedelta(days=60)).isoformat()
        st["reminders"] = {k: v for k, v in st["reminders"].items() if v > cutoff}
        save_json(state_path, st)

    if not new_items and not reminders and not today:
        print("通知する内容はありません")
        commit(False)
        return

    msg = build_message(new_items, reminders, now, app_url, today, talent.get("app_name", "今日も、はっすん。"))
    day, month = now.strftime("%Y-%m-%d"), now.strftime("%Y-%m")
    if st["daily"].get(day, 0) >= conf.get("max_push_per_day", 6) or st["monthly"].get(month, 0) >= conf.get("monthly_push_limit", 180):
        _log_error("送信上限（1日または1か月）に達したため通知を見送りました")
        commit(False)
        return

    if dry_run:
        print("---- ドライラン（LINE未設定のため送信しません）----")
        print(msg)
        commit(False)
        return

    try:
        _post("push", {"to": to, "messages": [{"type": "text", "text": msg}]}, token)
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:300]
        _log_error(f"LINE送信失敗 HTTP {e.code}: {detail}")
        commit(False)
        sys.exit(1)
    except Exception as e:  # noqa: BLE001
        _log_error(f"LINE送信失敗: {e}")
        commit(False)
        sys.exit(1)
    st["daily"] = {day: st["daily"].get(day, 0) + 1}
    st["monthly"] = {month: st["monthly"].get(month, 0) + 1}
    commit(True)
    print(f"LINEに送信しました（新着{len(new_items)}件・リマインド{len(reminders)}件・今日の出演{len(today)}件）")


def _log_error(message: str) -> None:
    path = DATA_DIR / "errors.json"
    data = load_json(path, {"errors": []})
    data["errors"].append({"at": datetime.now(JST).replace(microsecond=0).isoformat(), "source": "line", "kind": "notify", "message": message})
    save_json(path, {"errors": data["errors"][-300:]})
    print("[ERROR]", message, file=sys.stderr)


def main() -> None:
    ap = argparse.ArgumentParser(description="LINE通知")
    ap.add_argument("--talent", default="ohashi")
    ap.add_argument("--dry-run", action="store_true", help="送信せず内容を表示するだけ")
    args = ap.parse_args()
    run(args.talent, args.dry_run)


if __name__ == "__main__":
    main()
