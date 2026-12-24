import json
import math
import os
import re
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from flask import Flask, jsonify, request, send_from_directory

app = Flask(__name__)

DATA_DIR = os.environ.get("DATA_DIR", ".")
CACHE_PATH = os.path.join(DATA_DIR, "prices_cache.json")
CHART_CACHE_DIR = os.path.join(DATA_DIR, "chart_cache")
KST = timezone(timedelta(hours=9))

APP_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_ASSET_DIR = os.path.join(APP_DIR, "static")

def _load_portfolio_config():
    """로컬 portfolio_data.json이 있으면 우선 사용하고, 없으면 data.sample.json을 불러옵니다."""
    for candidate in (
        os.path.join(DATA_DIR, "portfolio_data.json"),
        os.path.join(APP_DIR, "portfolio_data.json"),
        os.path.join(APP_DIR, "data.sample.json"),
    ):
        if os.path.exists(candidate):
            try:
                with open(candidate, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
    return {"accounts": [], "holdings": [], "custom_lines": {}}

def _load_journal_config():
    """로컬 journal_data.json이 있으면 우선 사용하고, 없으면 journal.sample.json을 불러옵니다."""
    for candidate in (
        os.path.join(DATA_DIR, "journal_data.json"),
        os.path.join(APP_DIR, "journal_data.json"),
        os.path.join(APP_DIR, "journal.sample.json"),
    ):
        if os.path.exists(candidate):
            try:
                with open(candidate, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict) and isinstance(data.get("trades"), list):
                    return data
            except Exception:
                pass
    return {"trades": []}

_CFG = _load_portfolio_config()
CUSTOM_LINES = _CFG.get("custom_lines", {})
ACCOUNTS = _CFG.get("accounts", [])
HOLDINGS = _CFG.get("holdings", [])
JOURNAL = _load_journal_config()

DEFAULT_FX = 1350.0


def read_cache():
    if not os.path.exists(CACHE_PATH):
        return None
    try:
        with open(CACHE_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def write_cache(data):
    tmp = f"{CACHE_PATH}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, CACHE_PATH)


def fetch_kr_price(code):
    try:
        url = f"https://m.stock.naver.com/api/stock/{code}/basic"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=5) as r:
            d = json.loads(r.read().decode("utf-8"))
        price = int(str(d["closePrice"]).replace(",", ""))
        pct = float(d.get("fluctuationsRatio") or 0)
        return code, {"price": price, "pct": pct, "status": d.get("marketStatus", "")}
    except Exception:
        return code, None


def calc_rsi_wilder(closes, period=14):
    if len(closes) < period + 1:
        return None
    gains = []
    losses = []
    for i in range(1, period + 1):
        diff = closes[i] - closes[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    for i in range(period + 1, len(closes)):
        diff = closes[i] - closes[i - 1]
        g = max(diff, 0.0)
        l = max(-diff, 0.0)
        avg_gain = (avg_gain * (period - 1) + g) / period
        avg_loss = (avg_loss * (period - 1) + l) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return round(100.0 - (100.0 / (1.0 + rs)), 1)


def calc_mfi(highs, lows, closes, vols, period=14):
    if len(closes) < period + 1:
        return None
    tps = [(h + l + c) / 3.0 for h, l, c in zip(highs, lows, closes)]
    pos_mf = []
    neg_mf = []
    for i in range(1, len(tps)):
        rmf = tps[i] * max(vols[i], 0.0)
        if tps[i] > tps[i - 1]:
            pos_mf.append(rmf)
            neg_mf.append(0.0)
        elif tps[i] < tps[i - 1]:
            pos_mf.append(0.0)
            neg_mf.append(rmf)
        else:
            pos_mf.append(0.0)
            neg_mf.append(0.0)
    if len(pos_mf) < period:
        return None
    p_sum = sum(pos_mf[-period:])
    n_sum = sum(neg_mf[-period:])
    if n_sum == 0:
        return 100.0 if p_sum > 0 else 50.0
    mr = p_sum / n_sum
    return round(100.0 - (100.0 / (1.0 + mr)), 1)


def fetch_us_band_240m(sym):
    try:
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval=60m&range=2mo"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=5) as r:
            d = json.loads(r.read().decode("utf-8"))
        q = d["chart"]["result"][0]["indicators"]["quote"][0]
        bars = []
        for h, l, c, v in zip(q.get("high", []), q.get("low", []), q.get("close", []), q.get("volume", [])):
            if h is not None and l is not None and c is not None:
                bars.append((float(h), float(l), float(c), float(v or 0)))
        if len(bars) < 20:
            return None, None, False
        # Group into 4-hour (240m) chunks
        b240 = []
        for i in range(0, len(bars), 4):
            chunk = bars[i:i + 4]
            if not chunk:
                continue
            b240.append((
                max(x[0] for x in chunk),
                min(x[1] for x in chunk),
                chunk[-1][2],
                sum(x[3] for x in chunk),
            ))
        highs = [x[0] for x in b240]
        lows = [x[1] for x in b240]
        closes = [x[2] for x in b240]
        vols = [x[3] for x in b240]
        rsi = calc_rsi_wilder(closes, 14)
        mfi = calc_mfi(highs, lows, closes, vols, 14)
        # Check if RSI hit <=32 in recent 5 bars
        rsi_was_low = False
        for k in range(max(15, len(closes) - 5), len(closes) + 1):
            rk = calc_rsi_wilder(closes[:k], 14)
            if rk is not None and rk <= 32.0:
                rsi_was_low = True
                break
        return rsi, mfi, rsi_was_low
    except Exception:
        return None, None, False


def fetch_us_price(sym):
    try:
        rng = "5d" if sym == "KRW=X" else "3mo"
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval=1d&range={rng}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=6) as r:
            d = json.loads(r.read().decode("utf-8"))
        result = d["chart"]["result"][0]
        meta = result["meta"]
        q = result["indicators"]["quote"][0]
        price = float(meta["regularMarketPrice"])
        closes = [float(c) for c in q.get("close", []) if c is not None]
        lows = [float(x) for x in q.get("low", []) if x is not None]
        highs = [float(x) for x in q.get("high", []) if x is not None]
        prev = float(meta.get("previousClose") or (closes[-2] if len(closes) >= 2 else price))
        pct = ((price - prev) / prev * 100) if prev else 0.0
        out = {"price": round(price, 4), "pct": round(pct, 2)}

        if sym != "KRW=X" and len(closes) >= 20:
            win = closes[-20:]
            sma20 = sum(win) / 20.0
            var = sum((x - sma20) ** 2 for x in win) / 20.0
            std20 = math.sqrt(var)
            bb_low = sma20 - 2.0 * std20
            bb_up = sma20 + 2.0 * std20
            env_low = sma20 * 0.90
            env_up = sma20 * 1.10
            last_low = lows[-1] if lows else price
            last_high = highs[-1] if highs else price

            touch_low = (price <= bb_low) or (last_low <= bb_low) or (price <= env_low) or (last_low <= env_low)
            touch_up = (price >= bb_up) or (last_high >= bb_up) or (price >= env_up) or (last_high >= env_up)
            rsi240, mfi240, rsi_was_low = fetch_us_band_240m(sym)

            signal = "none"
            signal_label = "관망"
            if touch_low:
                if (rsi_was_low or (rsi240 is not None and rsi240 <= 30)) and (mfi240 is not None and mfi240 < 10):
                    signal = "buy2"
                    signal_label = "2차 매수"
                elif (rsi240 is not None and rsi240 > 30) and (mfi240 is not None and mfi240 < 10):
                    signal = "hold_rsi"
                    signal_label = "RSI>30 보류"
                else:
                    signal = "buy1"
                    signal_label = "1차 하단"
            elif touch_up:
                signal = "sell"
                signal_label = "상단 매도권"

            out["band"] = {
                "sma20": round(sma20, 2),
                "bb_low": round(bb_low, 2),
                "bb_up": round(bb_up, 2),
                "env_low": round(env_low, 2),
                "env_up": round(env_up, 2),
                "rsi240": rsi240,
                "mfi240": mfi240,
                "signal": signal,
                "signal_label": signal_label,
            }
        return sym, out
    except Exception:
        return sym, None


def initial_prices():
    kr = {}
    us = {}
    for h in HOLDINGS:
        if h["market"] == "KR":
            kr[h["code"]] = {"price": h["init_price"], "pct": 0.0, "status": ""}
        elif h["market"] == "US":
            us[h["code"]] = {"price": h["init_price"], "pct": 0.0}
    return {"kr": kr, "us": us, "fx": DEFAULT_FX, "updated_at": "샘플 기준", "ts": 0}


@app.get("/api/load")
def load():
    cached = read_cache()
    prices = cached if cached else initial_prices()
    return jsonify(
        accounts=ACCOUNTS,
        holdings=HOLDINGS,
        prices=prices,
        journal=JOURNAL,
    )


@app.get("/api/journal")
def journal():
    return jsonify(JOURNAL)


@app.get("/api/prices")
def prices():
    force = request.args.get("force") == "1"
    cached = read_cache()
    now = time.time()
    if cached and not force and (now - cached.get("ts", 0)) < 60:
        return jsonify(cached)

    kr_codes = sorted({h["code"] for h in HOLDINGS if h["market"] == "KR"})
    us_syms = sorted({h["code"] for h in HOLDINGS if h["market"] == "US"})

    base = cached if cached else initial_prices()
    kr_map = dict(base.get("kr", {}))
    us_map = dict(base.get("us", {}))
    fx = base.get("fx", DEFAULT_FX)

    with ThreadPoolExecutor(max_workers=12) as ex:
        for code, val in ex.map(fetch_kr_price, kr_codes):
            if val is not None:
                kr_map[code] = val
        for sym, val in ex.map(fetch_us_price, us_syms + ["KRW=X"]):
            if val is not None:
                if sym == "KRW=X":
                    fx = round(val["price"], 2)
                else:
                    us_map[sym] = val

    out = {
        "kr": kr_map,
        "us": us_map,
        "fx": fx,
        "updated_at": datetime.now(KST).strftime("%m/%d %H:%M"),
        "ts": now,
    }
    try:
        write_cache(out)
    except Exception:
        pass
    return jsonify(out)


def _safe_cache_key(text):
    return re.sub(r"[^A-Za-z0-9._-]", "_", str(text))


def _read_chart_cache(key, max_age=120):
    path = os.path.join(CHART_CACHE_DIR, f"{_safe_cache_key(key)}.json")
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
        if time.time() - d.get("_ts", 0) < max_age:
            return d
    except Exception:
        return None
    return None


def _write_chart_cache(key, payload):
    try:
        os.makedirs(CHART_CACHE_DIR, exist_ok=True)
        path = os.path.join(CHART_CACHE_DIR, f"{_safe_cache_key(key)}.json")
        tmp = f"{path}.{os.getpid()}.tmp"
        payload_with_ts = dict(payload)
        payload_with_ts["_ts"] = time.time()
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload_with_ts, f, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:
        pass


def _calc_rsi_series(closes, period=14):
    n = len(closes)
    out = [None] * n
    if n < period + 1:
        return out
    gains = []
    losses = []
    for i in range(1, period + 1):
        diff = closes[i] - closes[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))
    avg_g = sum(gains) / period
    avg_l = sum(losses) / period
    out[period] = 100.0 if avg_l == 0 else round(100.0 - (100.0 / (1.0 + avg_g / avg_l)), 2)
    for i in range(period + 1, n):
        diff = closes[i] - closes[i - 1]
        avg_g = (avg_g * (period - 1) + max(diff, 0.0)) / period
        avg_l = (avg_l * (period - 1) + max(-diff, 0.0)) / period
        out[i] = 100.0 if avg_l == 0 else round(100.0 - (100.0 / (1.0 + avg_g / avg_l)), 2)
    return out


def _calc_mfi_series(highs, lows, closes, vols, period=14):
    n = len(closes)
    out = [None] * n
    if n < period + 1:
        return out
    tps = [(h + l + c) / 3.0 for h, l, c in zip(highs, lows, closes)]
    pos = [0.0] * n
    neg = [0.0] * n
    for i in range(1, n):
        rmf = tps[i] * max(vols[i], 0.0)
        if tps[i] > tps[i - 1]:
            pos[i] = rmf
        elif tps[i] < tps[i - 1]:
            neg[i] = rmf
    for i in range(period, n):
        ps = sum(pos[i - period + 1:i + 1])
        ns = sum(neg[i - period + 1:i + 1])
        if ns == 0:
            out[i] = 100.0 if ps > 0 else 50.0
        else:
            out[i] = round(100.0 - (100.0 / (1.0 + ps / ns)), 2)
    return out


def _compute_indicators(bars, digits=2):
    closes = [b["c"] for b in bars]
    highs = [b["h"] for b in bars]
    lows = [b["l"] for b in bars]
    vols = [b["v"] for b in bars]
    n = len(bars)

    sma20 = [None] * n
    bb_up = [None] * n
    bb_low = [None] * n
    env_up = [None] * n
    env_low = [None] * n
    for i in range(19, n):
        win = closes[i - 19:i + 1]
        m = sum(win) / 20.0
        var = sum((x - m) ** 2 for x in win) / 20.0
        sd = math.sqrt(var)
        sma20[i] = round(m, digits)
        bb_up[i] = round(m + 2.0 * sd, digits)
        bb_low[i] = round(m - 2.0 * sd, digits)
        env_up[i] = round(m * 1.10, digits)
        env_low[i] = round(m * 0.90, digits)

    rsi14 = _calc_rsi_series(closes, 14)
    mfi14 = _calc_mfi_series(highs, lows, closes, vols, 14)
    return {
        "sma20": sma20,
        "bb_up": bb_up,
        "bb_low": bb_low,
        "env_up": env_up,
        "env_low": env_low,
        "rsi14": rsi14,
        "mfi14": mfi14,
    }


def _fetch_yahoo_chart_raw(sym, tf):
    if tf == "1w":
        interval, rng = "1wk", "3y"
    elif tf == "4h":
        interval, rng = "60m", "3mo"
    elif tf == "1h":
        interval, rng = "60m", "1mo"
    else:
        interval, rng = "1d", "1y"

    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?interval={interval}&range={rng}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=7) as r:
        data = json.loads(r.read().decode("utf-8"))
    result = data["chart"]["result"][0]
    meta = result.get("meta", {})
    ts_list = result.get("timestamp", []) or []
    q = result["indicators"]["quote"][0]
    opens = q.get("open", []) or []
    highs = q.get("high", []) or []
    lows = q.get("low", []) or []
    closes = q.get("close", []) or []
    vols = q.get("volume", []) or []

    rmp = meta.get("regularMarketPrice")
    rmt = meta.get("regularMarketTime")
    rmt_date = datetime.fromtimestamp(rmt, KST).strftime("%Y-%m-%d") if rmt else None

    bars = []
    for i, ts in enumerate(ts_list):
        o = opens[i] if i < len(opens) else None
        h = highs[i] if i < len(highs) else None
        l = lows[i] if i < len(lows) else None
        c = closes[i] if i < len(closes) else None
        v = vols[i] if i < len(vols) else 0
        dt = datetime.fromtimestamp(ts, KST)
        date_str = dt.strftime("%Y-%m-%d")
        # Yahoo 최신 일봉 close=None 버그 보정
        if c is None and tf == "1d" and rmp is not None and rmt_date == date_str:
            c = rmp
        if o is None or h is None or l is None or c is None:
            continue
        label = dt.strftime("%m/%d %H:%M") if tf in ("4h", "1h") else dt.strftime("%Y-%m-%d")
        bars.append({
            "t": label,
            "o": float(o),
            "h": float(h),
            "l": float(l),
            "c": float(c),
            "v": float(v or 0),
        })

    if tf == "4h" and bars:
        grouped = []
        for i in range(0, len(bars), 4):
            chunk = bars[i:i + 4]
            if not chunk:
                continue
            grouped.append({
                "t": chunk[-1]["t"],
                "o": chunk[0]["o"],
                "h": max(x["h"] for x in chunk),
                "l": min(x["l"] for x in chunk),
                "c": chunk[-1]["c"],
                "v": sum(x["v"] for x in chunk),
            })
        bars = grouped

    name = meta.get("longName") or meta.get("shortName") or sym
    cur = float(rmp) if rmp is not None else (bars[-1]["c"] if bars else 0.0)
    prev = float(meta.get("previousClose") or (bars[-2]["c"] if len(bars) >= 2 else cur))
    pct = ((cur - prev) / prev * 100.0) if prev else 0.0
    return {
        "bars": bars,
        "name": name,
        "currency": meta.get("currency", "USD"),
        "price": cur,
        "prev": prev,
        "pct": round(pct, 2),
        "source": "Yahoo Finance",
    }


def _fetch_naver_fchart(code, tf):
    n_tf = "week" if tf == "1w" else "day"
    url = f"https://fchart.stock.naver.com/sise.nhn?symbol={urllib.parse.quote(code)}&timeframe={n_tf}&count=240&requestType=0"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=7) as r:
        raw = r.read().decode("euc-kr", errors="replace")
    m_name = re.search(r'name="([^"]+)"', raw)
    name = m_name.group(1) if m_name else code
    bars = []
    for m in re.finditer(r'data="(\d{8})\|([\d.]+)\|([\d.]+)\|([\d.]+)\|([\d.]+)\|([\d.]+)"', raw):
        d_s, o, h, l, c, v = m.groups()
        bars.append({
            "t": f"{d_s[:4]}-{d_s[4:6]}-{d_s[6:8]}",
            "o": float(o),
            "h": float(h),
            "l": float(l),
            "c": float(c),
            "v": float(v),
        })
    cur = bars[-1]["c"] if bars else 0.0
    prev = bars[-2]["c"] if len(bars) >= 2 else cur
    pct = ((cur - prev) / prev * 100.0) if prev else 0.0
    return {
        "bars": bars,
        "name": name,
        "currency": "KRW",
        "price": cur,
        "prev": prev,
        "pct": round(pct, 2),
        "source": "네이버 증권",
    }


def _holding_meta(market, code):
    matches = [h for h in HOLDINGS if h["market"] == market and h["code"].upper() == code.upper()]
    if not matches:
        return None
    name = matches[0]["name"]
    if market == "KR":
        qty = sum(h["qty"] for h in matches)
        cost = sum(h["cost_krw"] for h in matches)
        return {"name": name, "qty": qty, "avg_price": round(cost / qty, 0) if qty else None}
    qty = sum(h["qty"] for h in matches)
    cost = sum(h["cost_usd"] for h in matches)
    return {"name": name, "qty": round(qty, 4), "avg_price": round(cost / qty, 2) if qty else None}


@app.get("/api/chart")
def chart():
    market = (request.args.get("market") or "KR").upper()
    code = (request.args.get("code") or "").strip().upper()
    tf = (request.args.get("tf") or "1d").lower()
    force = request.args.get("force") == "1"
    if not code:
        return jsonify(error="종목 코드가 필요해요."), 400
    if tf not in ("1d", "1w", "4h", "1h"):
        tf = "1d"
    if market not in ("KR", "US"):
        market = "KR" if re.fullmatch(r"[0-9A-Z]{6}", code) and code[0].isdigit() else "US"

    cache_key = f"{market}_{code}_{tf}"
    if not force:
        cached = _read_chart_cache(cache_key, max_age=120)
        if cached:
            cached.pop("_ts", None)
            return jsonify(cached)

    fetched = None
    if market == "KR":
        # 일봉/주봉은 네이버 fchart 우선(국내 종목·ETF 커버리지 안정적), 분봉은 야후 .KS/.KQ
        if tf in ("1d", "1w"):
            try:
                fetched = _fetch_naver_fchart(code, tf)
                if not fetched["bars"]:
                    fetched = None
            except Exception:
                fetched = None
        if fetched is None:
            for suffix in (".KS", ".KQ"):
                try:
                    fetched = _fetch_yahoo_chart_raw(code + suffix, tf)
                    if fetched["bars"]:
                        break
                except Exception:
                    fetched = None
    else:
        try:
            fetched = _fetch_yahoo_chart_raw(code, tf)
        except Exception:
            fetched = None

    if not fetched or not fetched.get("bars"):
        return jsonify(error="차트 데이터를 불러오지 못했어요. 종목 코드나 시간봉을 확인해 주세요."), 404

    digits = 0 if market == "KR" else 2
    bars = fetched["bars"]
    ind = _compute_indicators(bars, digits=digits)

    # 최대 150개 봉만 내려 응답 크기(192KB) 여유 있게 유지
    limit = 150
    start = max(0, len(bars) - limit)
    bars_out = [
        {
            "t": b["t"],
            "o": round(b["o"], digits),
            "h": round(b["h"], digits),
            "l": round(b["l"], digits),
            "c": round(b["c"], digits),
            "v": round(b["v"], 0),
        }
        for b in bars[start:]
    ]
    ind_out = {k: v[start:] for k, v in ind.items()}

    # 국내 보유 종목이면 현재가·등락률은 네이버 basic API로 최신화 시도
    price = round(fetched["price"], digits)
    pct = fetched["pct"]
    if market == "KR":
        _, live = fetch_kr_price(code)
        if live:
            price = live["price"]
            pct = live["pct"]

    hm = _holding_meta(market, code)
    name = hm["name"] if hm else fetched["name"]
    lines = []
    if hm and hm.get("avg_price"):
        lines.append({"label": "내 평단", "price": hm["avg_price"], "kind": "avg"})
    custom = CUSTOM_LINES.get(f"{market}:{code}")
    if custom:
        lines.append({"label": custom["label"], "price": custom["price"], "kind": "stop"})

    payload = {
        "market": market,
        "code": code,
        "name": name,
        "tf": tf,
        "currency": "KRW" if market == "KR" else fetched.get("currency", "USD"),
        "price": price,
        "pct": pct,
        "source": fetched["source"],
        "updated_at": datetime.now(KST).strftime("%m/%d %H:%M"),
        "bars": bars_out,
        "ind": ind_out,
        "lines": lines,
        "holding": hm,
    }
    _write_chart_cache(cache_key, payload)
    return jsonify(payload)


@app.get("/api/search")
def search():
    q = (request.args.get("q") or "").strip()
    if not q:
        # 빈 검색어면 보유 종목 목록을 빠르게 반환
        seen = set()
        out = []
        for h in HOLDINGS:
            if h["market"] not in ("KR", "US"):
                continue
            key = f"{h['market']}:{h['code']}"
            if key in seen:
                continue
            seen.add(key)
            out.append({
                "market": h["market"],
                "code": h["code"],
                "name": h["name"],
                "exchange": "보유" if h["market"] == "KR" else "US 보유",
                "held": True,
            })
        return jsonify(items=out)

    ql = q.lower()
    seen = set()
    items = []

    def add_item(market, code, name, exchange, held=False):
        key = f"{market}:{code.upper()}"
        if key in seen:
            return
        seen.add(key)
        items.append({
            "market": market,
            "code": code.upper() if market == "US" else code,
            "name": name,
            "exchange": exchange,
            "held": held,
        })

    # 1) 보유 종목 우선 매칭
    for h in HOLDINGS:
        if h["market"] not in ("KR", "US"):
            continue
        if ql in h["name"].lower() or ql in h["code"].lower():
            add_item(h["market"], h["code"], h["name"], "보유 · " + h["market"], held=True)

    # 2) 네이버 국내 종목 자동완성
    try:
        url = f"https://ac.stock.naver.com/ac?q={urllib.parse.quote(q)}&target=stock"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=5) as r:
            d = json.loads(r.read().decode("utf-8"))
        for it in d.get("items", [])[:10]:
            if it.get("nationCode") == "KOR" and it.get("category") in ("stock", "etf", "etn", None):
                add_item("KR", it["code"], it["name"], it.get("typeName") or "KRX")
    except Exception:
        pass

    # 3) Yahoo Finance 미국/해외 종목 검색 (6자리 국내 코드는 해외 검색을 건너뜀)
    try:
        if not re.fullmatch(r"\d{6}", q):
            url = f"https://query1.finance.yahoo.com/v1/finance/search?q={urllib.parse.quote(q)}&quotesCount=8&newsCount=0"
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=5) as r:
                d = json.loads(r.read().decode("utf-8"))
            for qt in d.get("quotes", []):
                sym = qt.get("symbol", "")
                qtype = qt.get("quoteType", "")
                if qtype not in ("EQUITY", "ETF", "INDEX"):
                    continue
                if sym.endswith(".KS") or sym.endswith(".KQ"):
                    continue
                if "." in sym and not sym.endswith("-B"):
                    continue
                name = qt.get("longname") or qt.get("shortname") or sym
                exch = qt.get("exchDisp") or qt.get("exchange") or "US"
                add_item("US", sym, name, exch)
    except Exception:
        pass

    # 4) 직접 코드/티커 입력 폴백
    if re.fullmatch(r"\d{6}", q):
        add_item("KR", q, q, "KRX 직접")
    elif re.fullmatch(r"[A-Za-z][A-Za-z0-9.-]{0,6}", q):
        add_item("US", q.upper(), q.upper(), "US 직접")

    return jsonify(items=items[:15])

@app.get("/")
def index():
    return send_from_directory(APP_DIR, "index.html")


# ===== PWA / 파비콘 정적 자산 =====
@app.get("/favicon.ico")
def favicon_ico():
    return send_from_directory(STATIC_ASSET_DIR, "favicon.ico", mimetype="image/x-icon")


@app.get("/favicon.svg")
def favicon_svg():
    return send_from_directory(STATIC_ASSET_DIR, "favicon.svg", mimetype="image/svg+xml")


@app.get("/apple-touch-icon.png")
def apple_touch_icon():
    return send_from_directory(STATIC_ASSET_DIR, "apple-touch-icon.png", mimetype="image/png")


@app.get("/icon-192.png")
def icon_192():
    return send_from_directory(STATIC_ASSET_DIR, "icon-192.png", mimetype="image/png")


@app.get("/icon-512.png")
def icon_512():
    return send_from_directory(STATIC_ASSET_DIR, "icon-512.png", mimetype="image/png")


@app.get("/manifest.json")
def web_manifest():
    return send_from_directory(STATIC_ASSET_DIR, "manifest.json", mimetype="application/manifest+json")


@app.after_request
def cache_ocr_static_assets(resp):
    # OCR 엔진·언어 데이터(수 MB)는 자주 바뀌지 않으므로 정적 캐시를 허용해 재다운로드를 줄입니다.
    try:
        if request.path.startswith("/static/ocr/"):
            resp.headers["Cache-Control"] = "public, max-age=86400"
            # .traineddata.gz는 tesseract.js가 브라우저에서 직접 gunzip 하므로
            # HTTP Content-Encoding(gzip)을 떼어 gzip 바이트 그대로 내려보냅니다.
            if request.path.endswith(".gz"):
                resp.headers.pop("Content-Encoding", None)
                resp.headers["Content-Type"] = "application/gzip"
    except Exception:
        pass
    return resp


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=False)
