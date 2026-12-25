"""台股交易日曆：XTAI 行事曆，再扣掉證交所公布、XTAI 卻沒有的休市日。

XTAI 會漏掉春節前「只辦結算、不開盤」的日子和補假：2022-02-04、2023-01-18、2027-02-02、2027-02-03、2027-04-06。
漏掉的話，排程會以為那天漏跑，整個連假每天寄失敗信。證交所讀不到時就只用 XTAI。
（和 wocker 的 strategy/tw_calendar.py 同一份，改一邊要記得改另一邊）
"""
import json
import ssl
import time
import urllib.request
from functools import lru_cache

import pandas as pd

URL = 'https://www.twse.com.tw/rwd/zh/holidaySchedule/holidaySchedule?response=json&date={}0101'
FIRST_YEAR = 2021  # 更早的年份證交所沒有放在這個網址

_CTX = ssl.create_default_context()
_CTX.verify_flags &= ~ssl.VERIFY_X509_STRICT  # 證交所憑證缺 SKI，OpenSSL 3 的嚴格檢查會擋


def _download(year):
    req = urllib.request.Request(URL.format(year), headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, context=_CTX, timeout=20) as res:
        return json.loads(res.read().decode('utf-8'))


def parse_closed_days(report, year):
    """公告裡休市的日子。公告也列了「開始交易日」「最後交易日」，那幾天有開盤，不算。"""
    if report.get('queryYear') != year:
        raise ValueError(f"要 {year} 年的公告，拿到的是 {report.get('queryYear')} 年")
    closed = set()
    for day, name, note in report.get('data') or []:
        name, note = name.strip(), note.strip()
        if not (name.endswith('交易日') and note.startswith(name[:-1])):
            closed.add(pd.Timestamp(day))
    return frozenset(closed)


@lru_cache(maxsize=None)
def official_closed_days(year):
    """證交所公布的那一年休市日；讀不到就是空的。"""
    error = None
    for wait in (0, 5):
        time.sleep(wait)
        try:
            return parse_closed_days(_download(year), year)
        except Exception as e:
            error = e
    print(f'::warning::讀不到證交所 {year} 年的休市日，只用 XTAI 行事曆: {error}')
    return frozenset()


class TwCalendar:
    """用法和 exchange_calendars 的行事曆一樣，只留用得到的兩個方法。"""

    def __init__(self):
        import exchange_calendars as xcals
        self._xtai = xcals.get_calendar('XTAI')

    def sessions_in_range(self, start, end):
        return [day for day in self._xtai.sessions_in_range(start, end) if not self._is_closed(day)]

    def is_session(self, day):
        return bool(self._xtai.is_session(day)) and not self._is_closed(day)

    @staticmethod
    def _is_closed(day):
        day = pd.Timestamp(day)
        return day.year >= FIRST_YEAR and day in official_closed_days(day.year)
