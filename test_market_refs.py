"""執行：python -m unittest test_market_refs（不會連網路）"""
import json
import os
import tempfile
import unittest
from unittest import mock

import pandas as pd

import market_refs as m
import update

FINAL = "本統計資訊含一般、零股、盤後定價、鉅額，不含拍賣、標購。"
EARLY = "本統計資訊含一般、零股、盤後定價，不含鉅額、拍賣、標購。"


def day(date, nets):
    return pd.DataFrame([[date, c, 0.0, n, 0.0, n] for c, n in nets.items()], columns=m.INST_COLUMNS)


class FinalInstTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.base = os.path.join(self.dir.name, "inst")
        m.INST_IS_FINAL.clear()

    def tearDown(self):
        self.dir.cleanup()

    def run_update(self, fetched, end="2026-12-24"):
        """fetched：日期 → 這次抓到的內容；沒有的日子當作休市"""
        asked = []

        def fetch(ymd):
            asked.append(ymd)
            return fetched.get(ymd, pd.DataFrame(columns=m.INST_COLUMNS))

        with mock.patch.object(m.time, "sleep"):
            out = m._update_history(self.base, m.INST_COLUMNS, fetch, "法人", end_date=end, verbose=False, recheck=3)
        return asked, out.set_index(["date", "code"])["total_net"]

    def test_從說明分辨初版和最終版(self):
        self.assertEqual([m._is_final_inst(n) for n in (["投信…", FINAL], [EARLY], [], None)], [True, False, False, False])

    def test_重抓最近三天_初版換成最終版(self):
        old = [day(d, {"2535": 282.0, "2330": 1.0}) for d in ("2026-12-18", "2026-12-21", "2026-12-22", "2026-12-23")]
        m._save_hist(self.base, pd.concat(old))
        asked, out = self.run_update({"20261221": day("2026-12-21", {"2535": 35586.0, "2330": 1.0, "9999": 5.0}), "20261224": day("2026-12-24", {"2330": 7.0})})
        self.assertEqual(asked, ["20261221", "20261222", "20261223", "20261224"])
        self.assertEqual(out["2026-12-21"].to_dict(), {"2330": 1.0, "2535": 35586.0, "9999": 5.0})
        self.assertEqual(out["2026-12-18"]["2535"], 282.0)  # 三天以前的不動
        self.assertEqual(out["2026-12-22"]["2535"], 282.0)  # 重抓失敗就保留原本的
        self.assertEqual(out["2026-12-24"].to_dict(), {"2330": 7.0})

    def test_以前的日子拿到初版_保留原本的_今天的初版照存(self):
        m._save_hist(self.base, day("2026-12-23", {"2330": 5.0}))
        m.INST_IS_FINAL.update({"2026-12-23": False, "2026-12-24": False})
        _, out = self.run_update({"20261223": day("2026-12-23", {"2330": 9.0}), "20261224": day("2026-12-24", {"2330": 7.0})})
        self.assertEqual([out["2026-12-23"]["2330"], out["2026-12-24"]["2330"]], [5.0, 7.0])
        self.assertEqual(m.INST_IS_FINAL, {"2026-12-24": False})

    def test_重抓到不完整的資料_保留原本的_也不算最終版(self):
        m._save_hist(self.base, day("2026-12-23", {str(c): 1.0 for c in range(1000, 1100)}))
        m.INST_IS_FINAL["2026-12-23"] = True
        _, out = self.run_update({"20261223": day("2026-12-23", {"1000": 9.0})}, end="2026-12-23")
        self.assertEqual([len(out), out["2026-12-23"]["1000"]], [100, 1.0])
        self.assertNotIn("2026-12-23", m.INST_IS_FINAL)

    def test_是不是最終版_這次沒抓到就沿用上次的判斷(self):
        path = os.path.join(self.dir.name, "signals.json")
        self.assertFalse(update.inst_is_final("2026-12-23", path))
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"date": "2026-12-23", "inst_final": True}, f)
        self.assertEqual([update.inst_is_final(d, path) for d in ("2026-12-23", "2026-12-24")], [True, False])
        m.INST_IS_FINAL["2026-12-23"] = False
        self.assertFalse(update.inst_is_final("2026-12-23", path))


if __name__ == "__main__":
    unittest.main()
