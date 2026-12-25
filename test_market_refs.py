"""執行：python -m unittest test_market_refs（不會連網路）"""
import json
import os
import tempfile
import unittest
from unittest import mock

import pandas as pd

import block_trades as bt
import market_refs as m
import update
import warrant_flows as wf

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


INST_FIELDS = ["證券代號", "證券名稱", "外陸資買賣超股數(不含外資自營商)", "外資自營商買賣超股數", "投信買賣超股數", "自營商買賣超股數", "三大法人買賣超股數"]
PRICE_FIELDS = ["證券代號", "成交股數", "成交筆數", "成交金額", "最高價", "最低價", "收盤價", "漲跌(+/-)", "最後揭示買價", "最後揭示買量", "最後揭示賣價", "最後揭示賣量", "標的代號", "標的名稱"]


class ShiftedRowsTest(unittest.TestCase):
    """證交所忙的時候，有些列的欄位會錯位：每一列都要核對，對不上的不能存"""

    def test_法人_三者相加要等於合計(self):
        rows = [["2330", "台積電", "-100", "10", "30", "5", "-55"], ["2317", "鴻海", "100", "0", "0", "0", "130"], ["2454", "聯發科", "1", "2", "3"]]
        with mock.patch.object(m, "_fetch_json", return_value={"stat": "OK", "fields": INST_FIELDS, "data": rows, "notes": [FINAL]}):
            df, bad, total = m._fetch_inst_once("20261224")
        self.assertEqual([df["code"].tolist(), df["total_net"].tolist(), bad, total], [["2330"], [-55.0], 2, 3])
        self.assertTrue(df.attrs["final"])

    def test_收盤價_要在最低和最高之間_沒成交的不算錯(self):
        def row(code, high, low, close):
            return [code, "1,000", "3", "10,000", high, low, close] + ["0"] * 7
        rows = [row("2330", "1,010.00", "990.00", "1,000.00"), row("1312A", "--", "--", "--"), row("2317", "200.00", "210.00", "200.00")]
        with mock.patch.object(m, "_fetch_json", return_value={"stat": "OK", "tables": [{"fields": PRICE_FIELDS, "data": rows}]}):
            df, bad, total = m._fetch_closes_once("20261224")
        self.assertEqual([df["code"].tolist(), df["close"].tolist(), bad, total], [["2330"], [1000.0], 1, 3])

    def test_鉅額_成交價乘股數要等於金額(self):
        rows = [["2330", "台積電", "配對交易", "1,000.00", "10,000", "10,000,000"], ["1476", "儒鴻", "配對交易", "", "540.09", "85,000"], ["總計", "", "", "", "95,000", "55,907,650"]]
        with mock.patch.object(bt, "_fetch_json", return_value={"stat": "OK", "data": rows}):
            df, bad, total = bt._fetch_once("20261224")
        self.assertEqual([df["code"].tolist(), bad, total], [["2330"], 1, 2])

    def warrants(self, call, put, stock="2330"):
        """call、put 是（代號, 股數, 金額, 最低, 收盤）；空的代表證交所說沒有資料。"""
        def reply(rows):
            data = [[code, vol, "1", value, "1.20", low, close, "<p>+</p>", "1.10", "5", "1.20", "5", stock, stock] for code, vol, value, low, close in rows]
            return {"stat": "OK", "tables": [{"fields": PRICE_FIELDS, "data": data}]} if rows else {"stat": "很抱歉，沒有符合條件的資料!"}
        with mock.patch.object(wf, "_fetch_json", side_effect=[reply(call), reply(put)]), mock.patch.object(wf.time, "sleep"):
            return wf._fetch_once("20261224")

    def test_權證_只看有成交的_錯位的不加進去(self):
        call = [("030001", "1,000", "1,100", "1.00", "1.10"), ("030002", "0", "0", "--", "--"), ("030003", "2,000", "9,999", "1.00", "<p>+</p>")]
        df, bad, total = self.warrants(call, [("03001P", "1,000", "700", "0.70", "0.70")])
        self.assertEqual([df["underlying"].tolist(), df["call_value"].tolist(), df["put_value"].tolist(), bad, total], [["2330"], [1100.0], [700.0], 1, 3])

    def test_權證_只有一邊有資料_當作抓取失敗(self):
        one = [("030001", "1,000", "1,100", "1.00", "1.10")]
        with self.assertRaisesRegex(RuntimeError, "沒有認購權證"):
            self.warrants([], one)
        with self.assertRaisesRegex(RuntimeError, "沒有認售權證"):
            self.warrants(one, [])
        self.assertTrue(self.warrants([], [])[0].empty)  # 休市日兩邊都沒有

    def test_權證_太久以前的沒寫標的_不能存成沒人買(self):
        one = [("030001", "1,000", "1,100", "1.00", "1.10")]
        with self.assertRaisesRegex(RuntimeError, "100% 沒寫標的代號"):
            self.warrants(one, one, stock=None)


if __name__ == "__main__":
    unittest.main()
