#!/usr/bin/env python3
"""
臺南 1999 每月派工案件：自動抓取與彙整

流程：
1. 在臺南市資料開放平台搜尋「1999每月派工案件」，找出每個年度的資料集
2. 進入每個年度資料集頁面，列出每個月份的資源
3. 下載每個月份的原始資料（優先用 CSV，失敗再試 JSON API）
4. 統一欄位名稱，依「內容的日期」判斷月份（平台上有標題標錯月份的檔案），存到 raw/YYYY-MM.csv
5. 彙整成儀表板需要的格式，存到 data/YYYY-MM.json，並更新 data/months.json

只用 Python 標準函式庫，不需要 pip install。
只有內容真的變動時才會改寫檔案，所以沒有新資料時 git 不會產生多餘的 commit。
已經下載過、而且不是最近幾個月的舊資料，之後不會每次重抓，以減輕政府網站負擔。

環境變數（可選）：
  START_YEAR_ROC  從哪一個民國年開始收錄，預設 114（= 2025 年）
  FULL_REFRESH    設為 1 時，所有月份都重新下載
"""

import calendar
import csv
import datetime as dt
import hashlib
import html
import io
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter, defaultdict

BASE = "https://data.tainan.gov.tw"
JSON_API = "https://soa.tainan.gov.tw/Api/Service/Get/{rid}"
SEARCH_KEYWORD = "1999每月派工案件"
START_YEAR_ROC = int(os.environ.get("START_YEAR_ROC", "114"))
FULL_REFRESH = os.environ.get("FULL_REFRESH") == "1"
RECENT_MONTHS = 3          # 最近幾個月每次都重新下載（平台可能會補資料）
SUSPECT_ROWS = 1000        # 平台有些月份剛好只有 1000 筆，判定為不完整

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW_DIR = os.path.join(ROOT, "raw")
DATA_DIR = os.path.join(ROOT, "data")
SOURCES_PATH = os.path.join(RAW_DIR, "_sources.json")

FIELDS = ["案件編號", "承辦機關", "建議日期", "除管日期", "案件類型", "案件事項", "區別", "陳情案件位置"]
REQUIRED = ["建議日期", "除管日期", "承辦機關", "案件類型", "案件事項", "區別"]

# 平台歷年用過的欄位名稱 → 本儀表板統一使用的名稱
ALIASES = {
    "立案日期": "建議日期",
    "結案日期": "除管日期",
    "行政區": "區別",
    "案件地點": "陳情案件位置",
    "主項": "案件類型",
    "子項": "案件事項",
}

# 案件事項的不同寫法 → 統一成 115 年的寫法
ITEM_ALIASES = {
    "水溝蓋損毀": "水溝蓋毀損",
    "公車動態LED跑馬燈資訊顯示異常": "公車動態LED跑馬燈故障",
}

WEEKDAYS = ["一", "二", "三", "四", "五", "六", "日"]  # Python: Monday = 0
UA = "Mozilla/5.0 (tainan-1999-dashboard)"


def log(msg):
    print(msg, flush=True)


def http_get(url, timeout=60, tries=3):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 * (i + 1))
    raise RuntimeError(f"下載失敗：{url}（{last}）")


def page_text(url):
    return http_get(url).decode("utf-8", errors="replace")


# ---------------------------------------------------------------- 找資料 ----

def discover_year_datasets():
    """回傳 {民國年: 資料集ID}"""
    s = page_text(f"{BASE}/DataSet?keyword={urllib.parse.quote(SEARCH_KEYWORD)}")
    found = {}
    matches = list(re.finditer(r"DataSet/Detail/([0-9a-f-]{36})", s))
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(s)
        chunk = html.unescape(re.sub(r"<[^>]+>", " ", s[m.end():end]))
        t = re.search(r"(\d{2,3})年臺南1999每月派工案件", chunk)
        if t:
            found.setdefault(int(t.group(1)), m.group(1))
    return found


def list_month_resources(dataset_id):
    """回傳 [(西元年, 月, 資源ID, 標題)]。同一標題重複上架時只取第一份。"""
    s = page_text(f"{BASE}/DataSet/Detail/{dataset_id}")
    out, seen_titles = [], set()
    for m in re.finditer(r'Resource/([0-9a-f-]{36})"[^>]*>([^<]+)<', s):
        title = html.unescape(m.group(2)).strip()
        t = re.match(r"(\d{2,4})年(\d{1,2})月臺南1999派工案件", title)
        if not t or title in seen_titles:
            continue
        seen_titles.add(title)
        y = int(t.group(1))
        year = y if y > 1911 else y + 1911   # 110 年的標題用西元年（2021年07月）
        out.append((year, int(t.group(2)), m.group(1), title))
    return out


# ---------------------------------------------------------------- 下載 ----

def normalize_rows(rows):
    """統一欄位名稱，並修正少數格式問題。"""
    out = []
    for r in rows:
        n = {}
        for k, v in r.items():
            if k is None:
                continue
            k = k.strip().lstrip("﻿")
            n[ALIASES.get(k, k)] = "" if v is None else str(v).strip()
        # 114 年 2 月：案件類型欄寫成「工務類_路面坑洞」，案件事項欄空白
        if not n.get("案件事項") and "_" in n.get("案件類型", ""):
            n["案件類型"], n["案件事項"] = n["案件類型"].split("_", 1)
        # 114 年 10–11 月有些事項前面多了編號，例如「05-路樹傾倒」
        item = re.sub(r"^\d+-", "", n.get("案件事項", ""))
        n["案件事項"] = ITEM_ALIASES.get(item, item)
        out.append(n)
    if not out or any(c not in out[0] for c in REQUIRED):
        raise ValueError(f"欄位不符：{list(rows[0].keys()) if rows else '沒有資料'}")
    return out


def parse_csv(b):
    return normalize_rows(list(csv.DictReader(io.StringIO(b.decode("utf-8-sig", errors="replace")))))


def parse_json(b):
    """JSON API 備援。API 外層結構沒有文件，所以寬鬆處理：找到第一個「字典組成的清單」。"""
    obj = json.loads(b.decode("utf-8-sig"))

    def find_list(o):
        if isinstance(o, list) and o and isinstance(o[0], dict):
            return o
        if isinstance(o, dict):
            for v in o.values():
                r = find_list(v)
                if r:
                    return r
        return None

    return normalize_rows(find_list(obj) or [])


def download(rid):
    errors = []
    try:
        return parse_csv(http_get(f"{BASE}/File/DirectDownload/{rid}", timeout=120)), "csv"
    except Exception as e:  # noqa: BLE001
        errors.append(f"CSV：{e}")
    try:
        return parse_json(http_get(JSON_API.format(rid=rid), timeout=120)), "json"
    except Exception as e:  # noqa: BLE001
        errors.append(f"JSON：{e}")
    raise RuntimeError("；".join(errors))


def content_month(rows):
    """依「建議日期」判斷這份檔案實際是哪個月的資料，回傳 (year, month) 或 None。"""
    c = Counter(r["建議日期"][:6] for r in rows if re.fullmatch(r"\d{8}", r.get("建議日期", "")))
    if not c:
        return None
    ym = c.most_common(1)[0][0]
    return int(ym[:4]), int(ym[4:])


def rows_to_csv_text(rows):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=FIELDS, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k, "") for k in FIELDS})
    return "﻿" + buf.getvalue()  # 加 BOM，用 Excel 開啟才不會亂碼


def read_raw_csv(path):
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


# ---------------------------------------------------------------- 彙整 ----

def ranked(counter):
    return [{"name": k, "count": v} for k, v in sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))]


def aggregate(rows, year, month, src):
    total = len(rows)
    days_in_month = calendar.monthrange(year, month)[1]

    daily = Counter()
    out_of_range = 0
    districts, agencies, matters, categories = Counter(), Counter(), Counter(), Counter()
    cross = defaultdict(Counter)
    filled = 0

    for r in rows:
        g = lambda k, d="未填寫": (r.get(k) or "").strip() or d  # noqa: E731
        raw_date = (r.get("建議日期") or "").strip()
        if re.fullmatch(r"\d{8}", raw_date) and raw_date[:6] == f"{year}{month:02d}":
            daily[int(raw_date[6:])] += 1
        else:
            out_of_range += 1
        dist, cat = g("區別"), g("案件類型", "未分類")
        districts[dist] += 1
        agencies[g("承辦機關")] += 1
        matters[g("案件事項")] += 1
        categories[cat] += 1
        cross[dist][cat] += 1
        close = (r.get("除管日期") or "").strip().lower()
        if close and close not in ("nan", "null", "none"):
            filled += 1

    daily_trend = [{
        "date": f"{year}/{month:02d}/{d:02d}",
        "label": f"{month}/{d}",
        "weekday": WEEKDAYS[dt.date(year, month, d).weekday()],
        "count": daily.get(d, 0),
    } for d in range(1, days_in_month + 1)]

    # 資料品質提醒
    warnings, notes = [], []
    covered_days = sum(1 for d in daily_trend if d["count"] > 0)
    if total == SUSPECT_ROWS:
        msg = f"平台提供的檔案剛好只有 {SUSPECT_ROWS:,} 筆，應該不是完整的月份資料（一般月份約 2,000–5,000 筆），數字不能直接和其他月份比較。"
        if covered_days < days_in_month - 1:
            last_day = max(d for d in daily if daily[d] > 0)
            msg += f"這份資料只涵蓋到 {month}/{last_day}。"
        warnings.append(msg)
    if src.get("titleMismatch"):
        notes.append(f"平台上標題為「{src['title']}」的檔案，內容其實是 {year} 年 {month} 月的資料，已依內容歸類。")
    if src.get("legacyColumns"):
        notes.append("這個月份的原始欄位是「立案日期／結案日期／行政區」，已分別對應到本儀表板的「建議日期／除管日期／區別」。")

    cat_order = [c["name"] for c in ranked(categories)]
    dist_order = [d["name"] for d in ranked(districts) if d["name"] != "不分區"]
    if "不分區" in districts:
        dist_order.append("不分區")

    return {
        "month": f"{year}-{month:02d}",
        "label": f"{year} 年 {month} 月",
        "rocLabel": src["title"],
        "resourceId": src["rid"],
        "sourceUrl": f"{BASE}/Resource/{src['rid']}",
        "dateRange": [f"{year}/{month:02d}/01", f"{year}/{month:02d}/{days_in_month:02d}"],
        "totalRows": total,
        "outOfRangeRows": out_of_range,
        "warnings": warnings,
        "notes": notes,
        "dailyTrend": daily_trend,
        "districts": ranked(districts),
        "agencies": ranked(agencies),
        "matters": ranked(matters),
        "heatmapCategories": cat_order,
        "heatmapRows": [{"district": d, "values": [cross[d].get(c, 0) for c in cat_order]} for d in dist_order],
        "closureStatus": [
            {"label": "有填寫除管日期", "count": filled, "color": "#10b981"},
            {"label": "除管日期空白", "count": total - filled, "color": "#f43f5e"},
        ],
    }


# ---------------------------------------------------------------- 寫檔 ----

def write_if_changed(path, text):
    old = None
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            old = f.read()
    if old == text:
        return False
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    return True


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n"


def month_range(first, last):
    y, m = first
    while (y, m) <= last:
        yield y, m
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def main():
    os.makedirs(RAW_DIR, exist_ok=True)
    os.makedirs(DATA_DIR, exist_ok=True)

    # 以前下載過的檔案紀錄：資源ID → 實際月份、筆數等
    sources = {}
    if os.path.exists(SOURCES_PATH):
        with open(SOURCES_PATH, encoding="utf-8") as f:
            sources = json.load(f)

    datasets = discover_year_datasets()
    if not datasets:
        log("找不到任何年度資料集，平台可能暫時無法使用或改版。這次不更新任何檔案。")
        return 1
    years = sorted(y for y in datasets if y >= START_YEAR_ROC)
    log(f"找到年度資料集：{sorted(datasets)}，收錄：{years}")

    resources = []
    for roc in years:
        resources += list_month_resources(datasets[roc])
    resources.sort(key=lambda r: (r[0], r[1]))
    title_months = sorted({(y, m) for y, m, _, _ in resources})
    recent = set(title_months[-RECENT_MONTHS:])

    # month -> (rows 或 None 表示沿用 raw, 來源資訊)
    picked = {}
    changed, failed = [], []

    for (y, m, rid, title) in resources:
        known = sources.get(rid)
        needs_download = (
            FULL_REFRESH or known is None or (y, m) in recent
            or known.get("rows") == SUSPECT_ROWS
            or not os.path.exists(os.path.join(RAW_DIR, f"{known.get('month')}.csv"))
        )
        rows = None
        if needs_download:
            try:
                rows, via = download(rid)
                cm = content_month(rows)
                if not cm:
                    raise ValueError("檔案裡沒有可辨識的日期")
                info = {
                    "title": title, "titleMonth": f"{y}-{m:02d}", "month": f"{cm[0]}-{cm[1]:02d}",
                    "rows": len(rows), "via": via,
                }
                sources[rid] = info
                log(f"  {title}：{len(rows):,} 筆（{via}）" + ("" if (cm == (y, m)) else f" ⚠ 內容是 {info['month']}"))
            except Exception as e:  # noqa: BLE001
                failed.append(title)
                if known is None:
                    log(f"  {title}：下載失敗且沒有舊資料，略過（{e}）")
                    continue
                log(f"  {title}：下載失敗，沿用上次的資料（{e}）")
        info = sources[rid]
        key = info["month"]
        # 同一個月份有多份檔案時（例如標錯月份造成重複），保留筆數最多的那份
        if key in picked and picked[key][1]["rows"] >= info["rows"]:
            log(f"  {title}：和其他檔案同為 {key} 的資料，略過重複的這份")
            continue
        picked[key] = (rows, {**info, "rid": rid})

    in_scope = {rid for (_, _, rid, _) in resources}
    sources = {rid: v for rid, v in sources.items() if rid in in_scope}
    with open(SOURCES_PATH, "w", encoding="utf-8") as f:
        json.dump(dict(sorted(sources.items(), key=lambda kv: kv[1]["month"])), f, ensure_ascii=False, indent=1)
        f.write("\n")

    months_index = []
    for key in sorted(picked):
        rows, info = picked[key]
        raw_path = os.path.join(RAW_DIR, f"{key}.csv")
        if rows is not None:
            if write_if_changed(raw_path, rows_to_csv_text(rows)):
                changed.append(f"raw/{key}.csv")
        if not os.path.exists(raw_path):
            continue
        year, month = int(key[:4]), int(key[5:])
        src = {
            "rid": info["rid"],
            "title": info["title"],
            "titleMismatch": info["titleMonth"] != key,
            "legacyColumns": (year, month) < (2024, 10),   # 113 年 10 月起改用新欄位名稱
        }
        agg = aggregate(read_raw_csv(raw_path), year, month, src)
        if write_if_changed(os.path.join(DATA_DIR, f"{key}.json"), dump(agg)):
            changed.append(f"data/{key}.json")
        months_index.append({
            "month": key,
            "label": agg["label"],
            "rocLabel": info["title"],
            "totalRows": agg["totalRows"],
            "incomplete": bool(agg["warnings"]),
            "sourceUrl": agg["sourceUrl"],
        })

    have = {m["month"] for m in months_index}
    first = min(picked)
    last = max(picked)
    missing = [f"{y}-{m:02d}" for y, m in month_range((int(first[:4]), int(first[5:])), (int(last[:4]), int(last[5:])))
               if f"{y}-{m:02d}" not in have]

    months_index.sort(key=lambda m: m["month"], reverse=True)
    index_path = os.path.join(DATA_DIR, "months.json")
    old_index = {}
    if os.path.exists(index_path):
        with open(index_path, encoding="utf-8") as f:
            old_index = json.load(f)

    if changed or old_index.get("months") != months_index or old_index.get("missingMonths") != missing:
        last_changed = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")
    else:
        last_changed = old_index.get("lastChanged")

    index = {"lastChanged": last_changed, "missingMonths": missing, "months": months_index}
    if write_if_changed(index_path, json.dumps(index, ensure_ascii=False, indent=2) + "\n"):
        changed.append("data/months.json")

    incomplete = [m["month"] for m in months_index if m["incomplete"]]
    log(f"完成：{len(months_index)} 個月份，變動 {len(changed)} 個檔案。")
    if missing:
        log(f"平台缺少的月份：{'、'.join(missing)}")
    if incomplete:
        log(f"資料不完整的月份：{'、'.join(sorted(incomplete))}")
    if failed:
        log(f"注意：{len(failed)} 份檔案這次下載失敗：{'、'.join(failed)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
