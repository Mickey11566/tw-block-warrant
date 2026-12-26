"""執行：python -m unittest test_update（不會連網路）"""
import contextlib
import io
import unittest

import pandas as pd

import update


def days(*dates):
    return pd.DataFrame({"date": list(dates)})


class CommonDayTest(unittest.TestCase):
    def common(self, **sources):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            day = update.common_day(**sources)
        return day, out.getvalue()

    def test_四種都有_用最新一天_不提醒(self):
        full = days("2026-12-24", "2026-12-28")
        self.assertEqual(self.common(鉅額=full, 權證=full, 收盤價=full, 法人=full), ("2026-12-28", ""))

    def test_少一種_停在大家都有的那天_並說是哪一種(self):
        full, late = days("2026-12-24", "2026-12-28"), days("2026-12-23", "2026-12-24")
        for name in ("鉅額", "權證", "收盤價", "法人"):
            sources = {**dict.fromkeys(("鉅額", "權證", "收盤價", "法人"), full), name: late}
            day, log = self.common(**sources)
            self.assertEqual(day, "2026-12-24")
            self.assertIn("::warning::2026-12-28 的資料不齊，先用 2026-12-24 的", log)
            self.assertIn(f"{name}到 2026-12-24", log)

    def test_有一種是空的_不判定(self):
        self.assertIsNone(self.common(鉅額=days(), 權證=days("2026-12-24"))[0])


if __name__ == "__main__":
    unittest.main()
