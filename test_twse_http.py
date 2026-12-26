"""執行：python -m unittest test_twse_http（不會連網路）"""
import io
import json
import unittest
from datetime import date
from unittest import mock

import twse_http as h

T86 = "https://www.twse.com.tw/rwd/zh/fund/T86?date=20261224&selectType=ALLBUT0999&response=json"
RIGHT = {"stat": "OK", "title": "115年12月24日 三大法人買賣超日報"}
WRONG = {"stat": "OK", "title": "114年12月18日 三大法人買賣超日報"}


class WasOpenTest(unittest.TestCase):
    def ask(self, day, **reply):
        with mock.patch.object(h, "fetch_json", **reply), mock.patch("builtins.print"):
            return h.was_open(date.fromisoformat(day))

    def test_颱風假不在每月成交資訊裡(self):
        month = {"data": [["115/10/22", "1"], ["115/10/26", "2"]]}
        self.assertTrue(self.ask("2026-10-22", return_value=month))
        self.assertFalse(self.ask("2026-10-23", return_value=month))

    def test_問不到就當作有開盤(self):
        self.assertTrue(self.ask("2026-10-23", side_effect=OSError("連不上")))
        self.assertTrue(self.ask("2026-10-23", return_value={"stat": "很抱歉，沒有符合條件的資料!"}))


class OtherDayTest(unittest.TestCase):
    def test_核對標題上的日期(self):
        self.assertFalse(h.is_other_day(RIGHT, T86))
        self.assertTrue(h.is_other_day(WRONG, T86))
        self.assertFalse(h.is_other_day({"stat": "很抱歉，沒有符合條件的資料!"}, T86))  # 休市日沒有標題
        self.assertFalse(h.is_other_day(WRONG, "https://example.com/?response=json"))  # 網址沒有日期

    def test_多張表_有一張寫對日期就好(self):
        tables = [{"title": "價格指數(跨市場)"}, {}, {"title": "115年12月24日 每日收盤行情"}]
        self.assertFalse(h.is_other_day({"tables": tables}, T86))
        self.assertTrue(h.is_other_day({"tables": [{"title": "114年12月18日 每日收盤行情"}]}, T86))

    def fetch(self, *replies):
        bodies = [io.BytesIO(json.dumps(r).encode("utf-8")) for r in replies]
        with mock.patch.object(h.urllib.request, "urlopen", side_effect=bodies), mock.patch.object(h.time, "sleep"):
            return h.fetch_json(T86)

    def test_拿到別天的就重抓_一直不對就當作失敗(self):
        self.assertEqual(self.fetch(WRONG, RIGHT), RIGHT)
        with self.assertRaisesRegex(RuntimeError, "別天的報表"):
            self.fetch(WRONG, WRONG, WRONG)


class CleanRowsTest(unittest.TestCase):
    def fetch(self, *replies):
        with mock.patch.object(h.time, "sleep"), mock.patch("builtins.print"):
            return h.fetch_clean(mock.Mock(side_effect=replies), "法人")

    def test_有壞列就重抓_都對了就停(self):
        self.assertEqual(self.fetch(("a", 0, 100)), "a")
        self.assertEqual(self.fetch(("a", 30, 100), ("b", 0, 100)), "b")

    def test_一直有壞列_少的話用最少的那次_太多就當作失敗(self):
        self.assertEqual(self.fetch(("a", 9, 100), ("b", 2, 100), ("c", 4, 100)), "b")
        with self.assertRaisesRegex(RuntimeError, "6 列數字對不上"):
            self.fetch(*[("a", 6, 100)] * 3)

    def test_第一次就失敗要拋出來_重抓才失敗就用前面那次(self):
        with self.assertRaisesRegex(RuntimeError, "斷線"):
            self.fetch(RuntimeError("斷線"))
        self.assertEqual(self.fetch(("a", 2, 100), RuntimeError("斷線")), "a")


if __name__ == "__main__":
    unittest.main()
