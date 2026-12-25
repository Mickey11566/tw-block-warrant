"""執行：python -m unittest test_tw_calendar（不會連網路）"""
import unittest
from unittest import mock

import pandas as pd

import tw_calendar as c

REPORT = {"queryYear": 2027, "data": [
    ["2027-02-01", "農曆春節前最後交易日", "農曆春節前最後交易。\r\n2月2日及2月3日市場無交易，僅辦理結算交割作業。\r\n"],
    ["2027-02-02", "市場無交易，僅辦理結算交割作業。", ""],
    ["2027-02-03", "市場無交易，僅辦理結算交割作業。", ""],
    ["2027-02-11", "農曆春節後開始交易日", "農曆春節後開始交易。"],
]}


class TwCalendarTest(unittest.TestCase):
    def setUp(self):
        c.official_closed_days.cache_clear()
        self.addCleanup(c.official_closed_days.cache_clear)

    def days(self, download):
        with mock.patch.object(c, "_download", side_effect=download), mock.patch.object(c.time, "sleep"), mock.patch("builtins.print"):
            days = c.TwCalendar().sessions_in_range(pd.Timestamp("2027-02-01"), pd.Timestamp("2027-02-12"))
        return [d.strftime("%m-%d") for d in days]

    def test_春節前只辦結算的兩天不是交易日(self):
        self.assertEqual(self.days(lambda year: REPORT), ["02-01", "02-11", "02-12"])

    def test_證交所讀不到或年份不對_就用原本的行事曆(self):
        xtai = ["02-01", "02-02", "02-03", "02-11", "02-12"]
        self.assertEqual(self.days(OSError("擋住了")), xtai)
        c.official_closed_days.cache_clear()
        self.assertEqual(self.days(lambda year: {**REPORT, "queryYear": 2026}), xtai)


if __name__ == "__main__":
    unittest.main()
