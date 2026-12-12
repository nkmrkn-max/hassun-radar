"""通信まわり。標準ライブラリだけで動くようにしている（pip install 不要）。

- 相手サーバーに負担をかけないよう、同じホストへは間隔を空けてアクセスする
- User-Agent で「個人用の低頻度ツール」であることを名乗る
"""
from __future__ import annotations

import gzip
import json
import time
import urllib.error
import urllib.parse
import urllib.request

USER_AGENT = "HassunRadar/0.1 (+personal fan tool; low-frequency polling)"
MIN_INTERVAL_SEC = 1.5  # 同一ホストへの最小アクセス間隔

_last_access: dict[str, float] = {}


class FetchError(Exception):
    pass


def _wait_for_host(host: str) -> None:
    last = _last_access.get(host)
    if last is not None:
        wait = MIN_INTERVAL_SEC - (time.monotonic() - last)
        if wait > 0:
            time.sleep(wait)
    _last_access[host] = time.monotonic()


def fetch_text(url: str, timeout: int = 25, retries: int = 2, headers: dict | None = None) -> str:
    host = urllib.parse.urlsplit(url).hostname or ""
    hdrs = {
        "User-Agent": USER_AGENT,
        "Accept-Language": "ja,en;q=0.5",
        "Accept-Encoding": "gzip",
    }
    if headers:
        hdrs.update(headers)
    last_err: Exception | None = None
    for attempt in range(retries + 1):
        _wait_for_host(host)
        req = urllib.request.Request(url, headers=hdrs)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as res:
                raw = res.read()
                if res.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                charset = res.headers.get_content_charset() or "utf-8"
                return raw.decode(charset, errors="replace")
        except urllib.error.HTTPError as e:
            last_err = FetchError(f"HTTP {e.code} {e.reason}: {url}")
            if e.code in (400, 401, 403, 404, 410):
                break  # 再試行しても無駄なエラー
        except Exception as e:  # noqa: BLE001 ネットワークエラー全般
            last_err = FetchError(f"{type(e).__name__}: {e}: {url}")
        if attempt < retries:
            time.sleep(3 * (attempt + 1))
    raise last_err or FetchError(url)


def fetch_json(url: str, **kw) -> object:
    text = fetch_text(url, headers={"Accept": "application/json"}, **kw)
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise FetchError(f"JSONとして読めません: {url}: {e}") from e
