import unittest
from datetime import datetime, timedelta
from unittest import mock

from collector.classify import importance, relevance
from collector.dedupe import find_similar_press, similarity
from collector.extract import JST, extract_deadlines
from collector.notify_line import collect_reminders
from collector.sources import starto

REF = datetime(2026, 12, 12, 9, 0, tzinfo=JST)
TALENT = {"display_name": "大橋和也", "group": "なにわ男子", "keywords_self": ["大橋和也", "はっすん"], "keywords_group": ["なにわ男子"]}


class ExtractTest(unittest.TestCase):
    def one(self, text):
        r = extract_deadlines(text, REF)
        self.assertEqual(len(r), 1, r)
        return r[0]

    def test_range_full(self):
        r = self.one("応募受付期間：12月1日(月)12:00～12月10日(水)23:59")
        self.assertEqual((r["kind"], r["start"], r["end"]), ("apply", "2026-12-01T12:00:00+09:00", "2026-12-10T23:59:00+09:00"))

    def test_slash_range_and_order(self):
        r = self.one("注文受付期間：11/30(月)12:00～12/6(日)23:00")
        self.assertEqual(r["kind"], "order")
        self.assertEqual(r["end"], "2026-12-06T23:00:00+09:00")

    def test_until(self):
        r = self.one("2026年12月20日(日)23:59まで応募受付")
        self.assertIsNone(r["start"])
        self.assertEqual(r["end"], "2026-12-20T23:59:00+09:00")

    def test_year_rollover(self):
        r = self.one("観覧募集 1月5日～10日")
        self.assertEqual(r["start"][:10], "2027-01-05")
        self.assertEqual(r["end"], "2027-01-10T23:59:00+09:00")

    def test_dot_sale(self):
        r = self.one("一般チケット\n2026.12.19 10:00 発売")
        self.assertEqual((r["kind"], r["start"]), ("sale", "2026-12-19T10:00:00+09:00"))

    def test_no_false_positive(self):
        self.assertEqual(extract_deadlines("価格 11,000円 1・2月合併号 12/18号", REF), [])
        self.assertEqual(extract_deadlines("12月14日(月)放送のテレビに出演", REF), [])
        self.assertEqual(extract_deadlines("受付中\n発送期間：12/14(月)～12/23(水)", REF), [])

    def test_24h(self):
        r = self.one("12月3日(水)24:00まで抽選受付")
        self.assertEqual(r["end"], "2026-12-04T00:00:00+09:00")


TICKET_PAGE = """【一般チケット】
一般チケット(プレイガイド)
11,500円(税込)
発売中
【大阪公演】
＜全席指定＞
■チケットぴあ
https://w.pia.jp/p/osaka/
お問い合わせ
■チケットぴあ
https://t.pia.jp/help/
2026.12.19 10:00 発売
【東京公演】
■チケットぴあ
https://w.pia.jp/p/tokyo/
"""


class TicketPageTest(unittest.TestCase):
    def test_onsale_and_vendor(self):
        r = extract_deadlines(TICKET_PAGE, REF)
        self.assertEqual(len(r), 2, r)
        self.assertTrue(r[0]["onsale"])
        self.assertEqual((r[0]["target"], r[0]["vendor"], r[0]["url"]), ("大阪公演", "チケットぴあ", "https://w.pia.jp/p/osaka/"))
        self.assertEqual(r[0]["ticket_type"], "一般チケット(プレイガイド)")
        self.assertEqual((r[1]["start"], r[1]["target"], r[1]["url"]), ("2026-12-19T10:00:00+09:00", "東京公演", "https://w.pia.jp/p/tokyo/"))

    def test_noon(self):
        r = extract_deadlines("会員受付期間(抽選) 12/1(火)11:00~12/3(木)昼12:00", REF)
        self.assertEqual(r[0]["end"], "2026-12-03T12:00:00+09:00")
        r = extract_deadlines("応募締切 12月20日 午後3時まで", REF)
        self.assertEqual(r[0]["end"], "2026-12-20T15:00:00+09:00")


class ClassifyTest(unittest.TestCase):
    def test_relevance(self):
        self.assertEqual(relevance("なにわ男子・大橋和也が主演", TALENT), "self")
        self.assertEqual(relevance("なにわ男子 新曲", TALENT), "group")
        self.assertEqual(relevance("無関係", TALENT, ["道枝駿佑"]), "member")
        self.assertEqual(relevance("無関係", TALENT), "none")

    def test_importance_ticket_deadline(self):
        it = {"category": "ticket", "relevance": "group", "reliability": "official", "title": "先行受付",
              "deadlines": [{"start": None, "end": (REF + timedelta(days=2)).isoformat()}]}
        self.assertEqual(importance(it, REF), 5)

    def test_tv_capped(self):
        it = {"category": "tv", "relevance": "self", "reliability": "official", "title": "番組出演決定", "deadlines": []}
        self.assertLessEqual(importance(it, REF), 3)


class DedupeTest(unittest.TestCase):
    def test_similar_press(self):
        a = {"id": "a", "reliability": "press", "title": "なにわ男子・大橋和也、主演映画の舞台挨拶で涙", "published": REF.isoformat()}
        b = {"id": "b", "reliability": "press", "title": "なにわ男子 大橋和也 主演映画の舞台挨拶で涙！", "published": REF.isoformat()}
        self.assertGreater(similarity(a["title"], b["title"]), 0.7)
        self.assertIs(find_similar_press(b, [a]), a)
        c = {"id": "c", "reliability": "press", "title": "なにわ男子 新曲MV公開", "published": REF.isoformat()}
        self.assertIsNone(find_similar_press(c, [a]))


class RemindTest(unittest.TestCase):
    def test_reminder_once_per_deadline(self):
        dl = {"kind": "apply", "start": None, "end": (REF + timedelta(hours=20)).isoformat()}
        items = [{"importance": 4, "relevance": "group", "title": f"告知{i}", "url": "u", "deadlines": [dl]} for i in range(3)]
        r = collect_reminders(items, [72, 24, 3], {}, REF)
        self.assertEqual(len(r), 1)
        rkey = r[0][3].split("\t")[0]
        self.assertTrue(rkey.endswith("|24"))
        self.assertEqual(collect_reminders(items, [72, 24, 3], {rkey: "x"}, REF), [])


NEWS_HTML = """
<li class="p-in_news__list-item"><div class="c-news"><div class="c-news__header"><div class="c-news__date">
<span class="c-date">2026.11.18</span></div><div class="c-news__tag"><span class="c-tag --movie">MOVIE</span></div></div>
<div class="c-news__inner"><div class="c-news__ttl">
<a href="https://example.com/movie/" class="c-news__ttl-inner" target="_blank">
<span class="c-ttl-2">大橋和也 主演「映画」公開決定！</span>
<!-- 見出し 閉じタグ -->
</a></div></div></div></li>
"""


class StartoParseTest(unittest.TestCase):
    def test_news(self):
        with mock.patch.object(starto, "fetch_text", return_value=NEWS_HTML):
            items = starto.fetch_news({"artist_code": "56"}, TALENT)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "大橋和也 主演「映画」公開決定！")
        self.assertEqual(items[0]["source_category"], "movie")
        self.assertTrue(items[0]["published"].startswith("2026-11-18"))

    def test_media_filter(self):
        data = {"items": [
            {"code": "1", "name": "番組A (TBS系)", "catecode": "tv", "link": "/s/p/media/detail/1?ima=1", "caption": "",
             "date_base": "2026/12/12", "date_show": "2026/12/01", "time": "25:30-",
             "tags_display": '{"str_code": "137", "str_artiname": "大橋和也", "category": "56"}'},
            {"code": "2", "name": "他グループの番組", "catecode": "tv", "link": "/x", "caption": "",
             "date_base": "2026/12/12", "date_show": "", "time": "",
             "tags_display": '{"str_code": "42", "str_artiname": "SixTONES", "category": "group"}'},
        ]}
        with mock.patch.object(starto, "fetch_json", return_value=data):
            items = starto.fetch_media({"artist_code": "56", "months_ahead": 0}, {**TALENT, "starto": {"self_artist_code": "137"}}, REF)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["artist_names"], ["大橋和也"])
        self.assertEqual(items[0]["event_start"], "2026-12-13T01:30:00+09:00")  # 25:30 = 翌1:30
        self.assertNotIn("ima=", items[0]["url"])


if __name__ == "__main__":
    unittest.main()
