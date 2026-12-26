"""
twse_http — TWSE 抓取共用工具：SSL 寬鬆 + retry-backoff 反爬蟲退避

TWSE 對高頻抓取的反爬蟲：不回 429，而是 `HTTP 307 Temporary Redirect`
（重導到擋頁）整段封鎖來源 IP。深挖狂抓（每次 ~1000+ 請求）易觸發。
本模組集中處理：
- SSL 寬鬆（TWSE 憑證缺 SKI 擴展，OpenSSL3 嚴格檢查會擋）。
- 遇 307/429/403/5xx 退避重試（給 TWSE 時間解除軟封鎖）。
- 節奏 REQUEST_PAUSE 可用環境變數 TWSTK_PAUSE 覆寫（深挖放慢避免觸發封鎖）。
- 核對報表標題上的日期：證交所忙的時候會回「別天的報表」
  （2025-12-18 的法人和收盤價，曾經被存成 2025-05-27、2025-07-10 等好幾天）。
- 核對每一列的數字：同樣是忙的時候，有些列的欄位會往後錯一格（fetch_clean）。
"""
import os
import re
import ssl
import json
import time
import urllib.request
import urllib.error

_CTX = ssl.create_default_context()
_CTX.verify_flags &= ~ssl.VERIFY_X509_STRICT

# 每請求間隔（秒）。深挖時設 TWSTK_PAUSE=6 之類放慢，避免踩反爬蟲。
REQUEST_PAUSE = float(os.environ.get("TWSTK_PAUSE", "3.0"))

# 退避秒數（遞增）。刻意精簡：持續封鎖時每請求最多浪費 ~33s，避免整段深挖
# 被塞爆到 timeout（大段深挖前應先小段探測封鎖是否解除）。
_RETRY_WAITS = (8, 25)
_RETRY_CODES = {307, 429, 403, 500, 502, 503, 504}


def is_other_day(data, url):
    """拿到的是不是別天的報表：網址寫 date=20261224，標題就要是「115年12月24日…」。沒有寫日期的不檢查。"""
    asked = re.search(r"[?&]date=(\d{4})(\d{2})(\d{2})", url)
    titles = [data.get("title")] + [t.get("title") for t in data.get("tables") or []]
    dated = [t for t in titles if re.match(r"\d+年\d+月\d+日", str(t))]
    if not asked or not dated:
        return False
    day = f"{int(asked[1]) - 1911}年{asked[2]}月{asked[3]}日"
    return not any(t.startswith(day) for t in dated)


def fetch_json(url, timeout=60):
    """抓 JSON；遇反爬蟲/暫時性錯誤退避重試，全部失敗才拋最後一個例外。"""
    last = None
    for wait in (0,) + _RETRY_WAITS:
        if wait:
            time.sleep(wait)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "twstk/1.0"})
            with urllib.request.urlopen(req, context=_CTX, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            if not is_other_day(data, url):
                return data
            last = RuntimeError(f"證交所回的是別天的報表: {url}")
        except urllib.error.HTTPError as e:
            last = e
            if e.code in _RETRY_CODES:
                continue           # 反爬蟲/暫時性 → 退避重試
            raise
        except urllib.error.URLError as e:
            last = e
            continue               # 網路暫時性 → 重試
    raise last


def was_open(day):
    """這天真的有開盤嗎：看證交所的每月成交資訊，颱風假也看得出來。問不到就當作有，寧可多提醒。"""
    try:
        rows = fetch_json(f"https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK?date={day:%Y%m}01&response=json")["data"]
    except Exception as e:
        print(f"::warning::查不到 {day} 有沒有開盤，當作有：{e}")
        return True
    return f"{day.year - 1911}/{day:%m/%d}" in {row[0] for row in rows}


def fetch_clean(fetch, label):
    """
    重抓到每一列的數字都對得上為止。fetch() 要回傳（對得上的資料, 對不上的列數, 總列數）。

    證交所忙的時候，有些列的欄位會錯位（例：鉅額交易的「股數」其實是成交價），隔一下重抓就正常。
    三次都有壞列：很少就用壞列最少的那次（少那幾檔），超過 5% 就當作失敗，由補洞機制下次再抓。
    """
    best = None
    for wait in (0,) + _RETRY_WAITS:
        if wait:
            time.sleep(wait)
        try:
            got = fetch()
        except Exception:
            if best is None:
                raise
            break                  # 重抓失敗，就用前面那次
        if best is None or got[1] < best[1]:
            best = got
        if not got[1]:
            break
        print(f"   ⚠️ {label} 有 {got[1]} 列數字對不上")
    data, bad, total = best
    if bad > 0.05 * total:
        raise RuntimeError(f"{label} 有 {bad} 列數字對不上（共 {total} 列）")
    return data
