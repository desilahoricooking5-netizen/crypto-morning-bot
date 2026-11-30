"""
Subah ki crypto pack (free, bina AI ke):
  - BTC, ETH, SOL ke daily charts (EMA 21/50/100/200, SMA 50/200, liquidity levels)
  - Order book "walls" (Bitstamp, na ho to Kraken) aur andaza lagayi gayi liquidation zones
  - Fear & Greed, dominance, total market cap aur unka matlab
  - Hindi audio ke liye chhota khulasa
Har hissa alag try/except mein hai, taake ek fail ho to baqi chalein.
"""
import base64
import html as H
import json
import os
import urllib.request

import numpy as np

import btc_chart as C

COINS = [
    ("BTC", "XBTUSD", "Bitcoin", "btcusd"),
    ("ETH", "ETHUSD", "Ethereum", "ethusd"),
    ("SOL", "SOLUSD", "Solana", "solusd"),
]
COLORS = {"BTC": "#f7931a", "ETH": "#8ea2ff", "SOL": "#14f195"}
MUTED, TEXT, CARD, LINE = "#94a3b8", "#f1f5f9", "#1e293b", "#334155"


def _get_json(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "crypto-morning-bot/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


# ------------------------------------------------------------------ order book
def fetch_book(pair, bitstamp):
    """(venue, asks, bids). Pehle Bitstamp (gehri book), phir Kraken."""
    try:
        d = _get_json(f"https://www.bitstamp.net/api/v2/order_book/{bitstamp}/")
        asks = [(float(p), float(v)) for p, v in d["asks"]]
        bids = [(float(p), float(v)) for p, v in d["bids"]]
        if asks and bids:
            return "Bitstamp", asks, bids
    except Exception as e:
        print("Bitstamp book fail:", str(e)[:100])
    d = _get_json(f"https://api.kraken.com/0/public/Depth?pair={pair}&count=500")
    if d.get("error"):
        raise RuntimeError(str(d["error"]))
    res = d["result"]
    key = list(res.keys())[0]
    asks = [(float(r[0]), float(r[1])) for r in res[key]["asks"]]
    bids = [(float(r[0]), float(r[1])) for r in res[key]["bids"]]
    return "Kraken", asks, bids


def top_walls(levels, price, side, band=0.12, bin_pct=0.004, n=3):
    """Bids neeche ki taraf aur asks upar ki taraf bin hote hain, taake ek hi bin mein dono na milen."""
    import math
    step = price * bin_pct
    acc = {}
    for p, v in levels:
        if abs(p / price - 1) > band:
            continue
        if side == "bid" and p > price:
            continue
        if side == "ask" and p < price:
            continue
        k = math.floor(p / step) if side == "bid" else math.ceil(p / step)
        usd, qty = acc.get(k, (0.0, 0.0))
        acc[k] = (usd + p * v, qty + v)
    out = []
    for k, (usd, qty) in sorted(acc.items(), key=lambda kv: -kv[1][0]):
        if all(abs(k - o[0]) >= 3 for o in out):
            out.append((k, usd, usd / qty if qty else k * step))
        if len(out) == n:
            break
    return [{"side": side, "price": avg, "usd": usd} for k, usd, avg in out]


# ------------------------------------------------------------ liquidation zones
def liq_zones(df, lookback=90, n=2, mmr=0.005, band=0.25):
    """
    Andaza (model): pichle `lookback` dinon ki har candle mein log aam leverage
    (10x, 25x, 50x) par long ya short khulte hain. Jin ki liquidation qeemat abhi
    tak chhui nahi, unhein jama kar ke zones bante hain. Asli data nahi.
    """
    d = df.iloc[-lookback:].reset_index(drop=True)
    price = df["close"].iloc[-1]
    lows, highs = d["low"].values, d["high"].values
    longs, shorts = [], []
    for i, r in d.iterrows():
        entry = (r["high"] + r["low"] + r["close"]) / 3
        after_low, after_high = lows[i:].min(), highs[i:].max()
        for lev, w in ((10, 0.5), (25, 0.3), (50, 0.2)):
            ll = entry * (1 - 1 / lev + mmr)
            sl = entry * (1 + 1 / lev - mmr)
            if ll < price and after_low > ll and ll > price * (1 - band):
                longs.append((ll, r["volume"] * w))
            if sl > price and after_high < sl and sl < price * (1 + band):
                shorts.append((sl, r["volume"] * w))
    step = price * 0.01

    def cluster(items, side):
        acc = {}
        for p, w in items:
            k = int(round(p / step))
            acc[k] = acc.get(k, 0.0) + w
        return acc

    la, sa = cluster(longs, "long"), cluster(shorts, "short")
    peak = max(list(la.values()) + list(sa.values()) + [1e-9])

    def pick(acc, side):
        out = []
        for k, w in sorted(acc.items(), key=lambda kv: -kv[1]):
            if all(abs(k - o[0]) >= 2 for o in out):
                out.append((k, w))
            if len(out) == n:
                break
        return [{"side": side, "mid": k * step, "lo": k * step - step / 2, "hi": k * step + step / 2,
                 "strength": w / peak * 100} for k, w in out]

    return pick(la, "long") + pick(sa, "short")


# ------------------------------------------------------------------ market mood
def fear_greed():
    d = _get_json("https://api.alternative.me/fng/?limit=31")["data"]
    g = lambda i: int(d[min(i, len(d) - 1)]["value"])
    return {"value": g(0), "label": d[0]["value_classification"], "yesterday": g(1),
            "week": g(7), "month": g(30)}


def dominance():
    d = _get_json("https://api.coingecko.com/api/v3/global")["data"]
    return {"btc": d["market_cap_percentage"]["btc"], "eth": d["market_cap_percentage"]["eth"],
            "mcap": d["total_market_cap"]["usd"], "chg24": d["market_cap_change_percentage_24h_usd"]}


def fg_meaning(v):
    if v <= 24:
        return ("Extreme fear", "bohat zyada dar",
                "log bohat dare hue hain aur bechne ka dabao zyada hai. Pehle bhi aisi satahon par bazaar kabhi kabhi neeche se palta hai, "
                "magar giravat kai hafte jaari bhi reh sakti hai. Isay akeli wajah na samjhein.")
    if v <= 44:
        return ("Fear", "dar", "ehtiyaat ka mahaul hai; log naye sauday kam kar rahe hain.")
    if v <= 55:
        return ("Neutral", "mutawazin", "na zyada dar, na zyada lalach; bazaar faisle ka intezar kar raha hai.")
    if v <= 74:
        return ("Greed", "lalach", "khareedaron ka josh hai; qeematein tezi se barh sakti hain, magar mehngi bhi ho sakti hain.")
    return ("Extreme greed", "bohat zyada lalach",
            "bohat josh aur lalach hai. Qeematein mehngi ho chuki hon to correction (giravat) ka khatra zyada hota hai.")


def mood_block(fg, dom):
    lines, html_rows = [], []
    if fg:
        en, ur, why = fg_meaning(fg["value"])
        lines.append(f"Fear & Greed index: {fg['value']} ({en}, yani {ur}). Kal {fg['yesterday']}, ek hafte pehle {fg['week']}, "
                     f"ek mahine pehle {fg['month']} tha.")
        lines.append(f"  Matlab: {why}")
    if dom:
        b = dom["btc"]
        if b >= 55:
            r = "Bitcoin ka palra bhari hai; paisa zyada tar BTC ya mehfooz jagah mein hai, altcoins aksar kamzor rehte hain."
        elif b >= 45:
            r = "Bitcoin aur altcoins ke beech tawazun hai."
        else:
            r = "Altcoins ka hissa zyada hai; paisa risk lene wale coins ki taraf ja raha hai."
        lines.append(f"BTC dominance: {b:.2f}%, ETH dominance: {dom['eth']:.2f}%. {r}")
        lines.append(f"Poore crypto market ka size: {dom['mcap'] / 1e12:.2f} trillion dollar ({dom['chg24']:+.2f}% pichle 24 ghante mein).")
    lines += [
        "",
        "In ka matlab (seedhi zubaan mein):",
        "- Fear & Greed 0 se 100 tak: 0-24 bohat dar, 25-44 dar, 45-55 mutawazin, 56-74 lalach, 75-100 bohat lalach. "
        "Zyada (greed) ho to qeematein mehngi ho sakti hain aur correction ka khatra barhta hai. Kam (fear) ho to log bech rahe hote hain; "
        "kabhi kabhi ye neeche se palatne ka mauqa hota hai, magar giravat jaari bhi reh sakti hai.",
        "- BTC dominance zyada: paisa Bitcoin ya mehfooz jagah ki taraf, altcoins (ETH, SOL) aksar peeche. Kam: paisa altcoins ki taraf (risk lene ka mood), "
        "'alt season' ka rujhan. Dhyan: dominance isliye bhi gir sakti hai ke Bitcoin khud gir raha ho, is liye isay qeemat ke saath dekhein.",
        "- Total market cap barhe to naya paisa aa raha hai, ghate to nikal raha hai.",
    ]
    text = "\n".join(lines)
    body = H.escape(text).replace("\n", "<br>")
    html = (
        f'<table width="100%" cellpadding="0" cellspacing="0" bgcolor="{CARD}" '
        f'style="background:{CARD};border-radius:14px;margin-bottom:18px"><tr><td style="padding:18px 20px">'
        f'<div style="font-size:12px;letter-spacing:2px;color:#38bdf8;font-weight:bold;margin-bottom:8px">BAZAAR KA MOOD AUR DOMINANCE</div>'
        f'<div style="color:{TEXT};font-size:14px;line-height:1.6">{body}</div></td></tr></table>'
    )
    return text, html


# ------------------------------------------------------------ liquidation chart
def liq_profile(df, lookback=90, band=0.18, bin_pct=0.004, mmr=0.005):
    """Poori liquidation map (andaza): har qeemat-bin ke liye long aur short ka wazan (0-100)."""
    d = df.iloc[-lookback:].reset_index(drop=True)
    price = float(df["close"].iloc[-1])
    lows, highs = d["low"].values, d["high"].values
    step = price * bin_pct
    nb = int(band / bin_pct)
    centers = price + step * np.arange(-nb, nb + 1)
    longw = np.zeros(len(centers))
    shortw = np.zeros(len(centers))
    for i, r in d.iterrows():
        entry = (r["high"] + r["low"] + r["close"]) / 3
        after_low, after_high = lows[i:].min(), highs[i:].max()
        for lev, w in ((10, 0.5), (25, 0.3), (50, 0.2)):
            ll = entry * (1 - 1 / lev + mmr)
            sl = entry * (1 + 1 / lev - mmr)
            if ll < price and after_low > ll:
                k = int(round((ll - price) / step)) + nb
                if 0 <= k < len(centers):
                    longw[k] += r["volume"] * w
            if sl > price and after_high < sl:
                k = int(round((sl - price) / step)) + nb
                if 0 <= k < len(centers):
                    shortw[k] += r["volume"] * w
    peak = max(longw.max(), shortw.max(), 1e-9)
    return centers, longw / peak * 100, shortw / peak * 100


def okx_liqs(sym):
    """OKX ki public API: aakhri 100 asli liquidations (free)."""
    d = _get_json("https://www.okx.com/api/v5/public/liquidation-orders"
                  f"?instType=SWAP&instFamily={sym}-USDT&state=filled")
    det = ((d.get("data") or [{}])[0]).get("details", [])
    return [{"px": float(x["bkPx"]), "sz": float(x["sz"]), "pos": x["posSide"], "ts": int(x["ts"])}
            for x in det if x.get("bkPx")]


def liq_card_text(price, okx):
    lines = [
        "Is chart ko kaise parhein:",
        "- Orange patti (neeche) = longs ki andaza lagayi gayi liquidation. Qeemat wahan pahunche to longs ki forced selling se giravat tez ho sakti hai.",
        "- Jamni patti (upar) = shorts ki andaza lagayi gayi liquidation. Qeemat wahan pahunche to shorts ki forced buying se tezi aa sakti hai.",
        "- Hara aur laal (beech ka panel) = Bitstamp order book ka asli jama hua size; khari lakeer wali jagah bari wall hai.",
        "- Daayen panel = OKX par haal ki ASLI liquidations (aakhri 100).",
    ]
    if okx:
        longs = [x for x in okx if x["pos"] == "long"]
        shorts = [x for x in okx if x["pos"] == "short"]
        ts = [x["ts"] for x in okx]
        mins = max((max(ts) - min(ts)) / 60000.0, 1.0)
        span = f"taqreeban {mins:.0f} minute" if mins < 120 else f"taqreeban {mins / 60:.1f} ghante"
        lines.append(f"OKX par aakhri {len(okx)} liquidations ({span}): {len(longs)} long aur {len(shorts)} short.")
        if len(longs) > len(shorts) * 1.5:
            lines.append("  Zyada long liquidate hue: girawat mein longs phanse hain.")
        elif len(shorts) > len(longs) * 1.5:
            lines.append("  Zyada short liquidate hue: tezi mein shorts phanse hain.")
        else:
            lines.append("  Long aur short kareeb barabar liquidate hue.")
        lines.append("  Ye sirf OKX ke aakhri 100 records hain, poore market ki mukammal tasveer nahi.")
    else:
        lines.append("OKX ki asli liquidation maloomat aaj nahi mil saki.")
    lines.append("Dhyan: orange aur jamni patti model ka andaza hain, asli data nahi.")
    return "\n".join(lines)


def plot_liq_chart(sym, name, df, extras, asks, bids, okx, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    price = float(df["close"].iloc[-1])
    centers, lw, sw = liq_profile(df)
    lo, hi = price * 0.86, price * 1.14
    fig = plt.figure(figsize=(14, 8.6), facecolor=C.BG)
    gs = fig.add_gridspec(1, 3, width_ratios=[3.1, 3.1, 1.4], wspace=0.04,
                          left=0.07, right=0.97, top=0.84, bottom=0.13)
    a1 = fig.add_subplot(gs[0, 0], facecolor=C.PANEL)
    a2 = fig.add_subplot(gs[0, 1], facecolor=C.PANEL, sharey=a1)
    a3 = fig.add_subplot(gs[0, 2], facecolor=C.PANEL, sharey=a1)

    h = (centers[1] - centers[0]) * 0.92
    a1.barh(centers, lw, height=h, color="#ff9800", alpha=0.92)
    a1.barh(centers, sw, height=h, color="#ab47bc", alpha=0.92)
    a1.set_xlim(0, 112)
    a1.set_title("Liquidation map (ESTIMATE)", color=C.TEXT, fontsize=10, pad=6)
    for z in (extras or {}).get("zones", []):
        col = "#ff9800" if z["side"] == "long" else "#ab47bc"
        a1.text(108, z["mid"], f"{C.fmt(z['mid'])}  ({(z['mid'] / price - 1) * 100:+.1f}%)", color="white",
                fontsize=8, va="center", ha="right",
                bbox=dict(boxstyle="round,pad=0.2", facecolor=col, edgecolor="none", alpha=0.85))

    # order book depth (cumulative, Bitstamp/Kraken)
    mx = 1.0
    if bids:
        bp = sorted([(p, v) for p, v in bids if p >= lo], key=lambda x: -x[0])
        if bp:
            px = np.array([p for p, _ in bp])
            cum = np.cumsum([p * v for p, v in bp]) / 1e6
            a2.fill_betweenx(px, 0, cum, color="#26c281", alpha=0.35)
            a2.plot(cum, px, color="#26c281", linewidth=1.4)
            mx = max(mx, cum.max())
    if asks:
        ap = sorted([(p, v) for p, v in asks if p <= hi], key=lambda x: x[0])
        if ap:
            px = np.array([p for p, _ in ap])
            cum = np.cumsum([p * v for p, v in ap]) / 1e6
            a2.fill_betweenx(px, 0, cum, color="#ef5350", alpha=0.35)
            a2.plot(cum, px, color="#ef5350", linewidth=1.4)
            mx = max(mx, cum.max())
    a2.set_xlim(0, mx * 1.18)
    venue = (extras or {}).get("venue", "exchange")
    a2.set_title(f"Order book depth ({venue}, million dollar)", color=C.TEXT, fontsize=10, pad=6)
    for w in (extras or {}).get("walls", []):
        col = "#26c281" if w["side"] == "bid" else "#ef5350"
        a2.hlines(w["price"], 0, mx * 1.18, color=col, linewidth=1.0, linestyle=(0, (3, 3)), alpha=0.9)
        a2.text(mx * 1.16, w["price"], f"wall {C.usd_fmt(w['usd'])}  {C.fmt(w['price'])}", color=col,
                fontsize=7.5, va="bottom", ha="right")

    # OKX recent real liquidations
    a3.set_title("OKX: aakhri 100 asli liquidations", color=C.TEXT, fontsize=8.5, pad=6)
    if okx:
        okx_s = sorted(okx, key=lambda x: x["ts"])
        n = len(okx_s)
        szs = np.array([x["sz"] for x in okx_s])
        scale = 160 / max(szs.max(), 1e-9)
        for i, x in enumerate(okx_s):
            col = "#ff9800" if x["pos"] == "long" else "#ab47bc"
            a3.scatter(i / max(n - 1, 1), x["px"], s=18 + x["sz"] * scale, color=col, alpha=0.8,
                       edgecolor="white", linewidth=0.3)
        a3.set_xlim(-0.08, 1.08)
        a3.set_xticks([0, 1])
        a3.set_xticklabels(["purani", "nayi"], color=C.TEXT, fontsize=8)
    else:
        a3.text(0.5, price, "data nahi mila", color=C.TEXT, fontsize=9, ha="center", va="center")
        a3.set_xlim(0, 1)
        a3.set_xticks([])

    for a in (a1, a2, a3):
        a.axhline(price, color="white", linewidth=1.0, alpha=0.9, zorder=5)
        a.set_ylim(lo, hi)
        for s in a.spines.values():
            s.set_color(C.GRID)
        a.grid(color=C.GRID, linewidth=0.5, alpha=0.7)
        a.tick_params(colors=C.TEXT, labelsize=8)
    a1.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: C.fmt(v)))
    a1.set_xticks([])
    a2.set_xticks(np.linspace(0, mx, 4))
    a2.set_xticklabels([f"{v:.1f}" for v in np.linspace(0, mx, 4)], color=C.TEXT, fontsize=8)
    plt.setp(a2.get_yticklabels(), visible=False)
    plt.setp(a3.get_yticklabels(), visible=False)
    a1.text(2, price, f" Qeemat {C.fmt(price)} ", color="black", fontsize=9, fontweight="bold", va="bottom",
            bbox=dict(boxstyle="round,pad=0.25", facecolor="white", edgecolor="none"), zorder=9)

    import pandas as pd
    last_date = pd.Timestamp(df["date"].iloc[-1]).strftime("%d %b %Y")
    fig.text(0.07, 0.935, f"{name} ({sym}/USD)  -  Liquidation Map + Order Book", color="white",
             fontsize=17, fontweight="bold")
    fig.text(0.07, 0.905, f"Kal ki daily close tak (UTC): {last_date}  |  Orange = long liquidation (neeche), "
             "Jamni = short liquidation (upar)  |  Hara/Laal = order book walls", color="#a9b4c8", fontsize=9)
    fig.text(0.97, 0.03, "Liquidation map model ka andaza hai, asli data nahi. Maloomat hai, mashwara nahi.",
             color="#7a8599", fontsize=8, ha="right")
    fig.savefig(path, dpi=130, facecolor=C.BG)
    plt.close(fig)


# ------------------------------------------------------------------- per coin
def coin_summary(df):
    last = C.add_indicators(df).iloc[-1]
    p = last["close"]
    above = [n for n in (21, 50, 100, 200) if p > last[f"ema{n}"]]
    trend = "bullish" if len(above) == 4 else ("bearish" if not above else "mixed")
    sup, res = C.key_levels(C.add_indicators(df))
    return {"price": p, "trend": trend, "above": above, "s1": sup[0], "r1": res[0],
            "ema_death": bool(last["ema50"] < last["ema200"])}


def build_coin(sym, pair, name, bitstamp, out_dir):
    df = C.fetch_candles(pair)
    if len(df) < 260:
        raise RuntimeError(f"{sym}: kam candles ({len(df)})")
    price = float(df["close"].iloc[-1])
    extras = {"zones": [], "walls": [], "venue": "exchange"}
    asks, bids = [], []
    try:
        extras["zones"] = liq_zones(df)
    except Exception as e:
        print(sym, "zones fail:", e)
    try:
        venue, asks, bids = fetch_book(pair, bitstamp)
        extras["venue"] = venue
        extras["walls"] = top_walls(bids, price, "bid", n=2) + top_walls(asks, price, "ask", n=2)
    except Exception as e:
        print(sym, "book fail:", e)
    path = os.path.join(out_dir, f"{sym.lower()}-chart.png")
    text = C.plot_chart(df, path, title=f"{name} ({sym}/USD)  Daily  -  EMA 21/50/100/200 + Liquidity",
                        extras=extras)
    with open(path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    summ = coin_summary(df)
    summ["longz"] = max([z for z in extras["zones"] if z["side"] == "long"], key=lambda z: z["strength"], default=None)
    summ["shortz"] = max([z for z in extras["zones"] if z["side"] == "short"], key=lambda z: z["strength"], default=None)
    coin = {"sym": sym, "name": name, "cid": f"{sym.lower()}-chart", "png_b64": b64, "text": text, "summary": summ}
    try:
        okx = []
        try:
            okx = okx_liqs(sym)
        except Exception as e:
            print(sym, "OKX liquidations fail:", str(e)[:100])
        lpath = os.path.join(out_dir, f"{sym.lower()}-liquidation.png")
        plot_liq_chart(sym, name, df, extras, asks, bids, okx, lpath)
        with open(lpath, "rb") as f:
            lb64 = base64.b64encode(f.read()).decode("ascii")
        coin["liq"] = {"cid": f"{sym.lower()}-liq", "png_b64": lb64, "text": liq_card_text(price, okx)}
        print(sym, "liquidation chart ban gayi.")
    except Exception as e:
        print(sym, "liquidation chart nahi ban saka:", e)
    return coin


# ----------------------------------------------------------------- Hindi audio
HI_FG = {"Extreme fear": "बहुत ज़्यादा डर", "Fear": "डर", "Neutral": "सामान्य",
         "Greed": "लालच", "Extreme greed": "बहुत ज़्यादा लालच"}
HI_NAMES = {"BTC": "बिटकॉइन", "ETH": "एथेरियम", "SOL": "सोलाना"}
HI_TREND = {"bearish": "ट्रेंड कमज़ोर है, कीमत चारों एक्सपोनेंशियल मूविंग एवरेज से नीचे है।",
            "bullish": "ट्रेंड मज़बूत है, कीमत चारों एक्सपोनेंशियल मूविंग एवरेज से ऊपर है।",
            "mixed": "बाज़ार मिला-जुला है, कीमत कुछ एवरेज के ऊपर और कुछ के नीचे है।"}


def audio_text(fg, dom, coins):
    parts = ["अब क्रिप्टो बाज़ार का हाल।"]
    if fg:
        en = fg_meaning(fg["value"])[0]
        parts.append(f"फ़ियर एंड ग्रीड इंडेक्स {fg['value']} है, यानी {HI_FG.get(en, en)}। "
                     f"एक हफ़्ते पहले यह {fg['week']} था। इंडेक्स ज़्यादा हो तो लोगों में लालच होता है और कीमतें महंगी हो सकती हैं। "
                     f"कम हो तो लोग डरे हुए होते हैं और बिकवाली का दबाव रहता है।")
    if dom:
        parts.append(f"बिटकॉइन डोमिनेंस {dom['btc']:.1f} प्रतिशत है। डोमिनेंस ज़्यादा हो तो पैसा बिटकॉइन की तरफ़ होता है और "
                     f"ऑल्टकॉइन कमज़ोर रहते हैं। कम हो तो पैसा ऑल्टकॉइन की तरफ़ जाता है।")
    for c in coins:
        s = c["summary"]
        line = (f"{HI_NAMES.get(c['sym'], c['name'])}: कल की क्लोज़ {C.fmt(s['price'])} डॉलर। {HI_TREND[s['trend']]} "
                f"नज़दीकी सपोर्ट {C.fmt(s['s1'])} और रेज़िस्टेंस {C.fmt(s['r1'])} पर है।")
        if s.get("longz"):
            line += f" नीचे लॉन्ग लिक्विडेशन ज़ोन अंदाज़े से {C.fmt(s['longz']['mid'])} के आसपास है।"
        if s.get("shortz"):
            line += f" ऊपर शॉर्ट लिक्विडेशन ज़ोन अंदाज़े से {C.fmt(s['shortz']['mid'])} के आसपास है।"
        parts.append(line)
    parts.append("लिक्विडेशन ज़ोन एक अंदाज़ा हैं, असली डेटा नहीं।")
    return " ".join(parts)


# ------------------------------------------------------------------------ main
def build_all(out_dir="."):
    pack = {"coins": [], "mood_text": "", "mood_html": "", "audio_hi": ""}
    fg = dom = None
    try:
        fg = fear_greed()
    except Exception as e:
        print("Fear&Greed fail:", e)
    try:
        dom = dominance()
    except Exception as e:
        print("Dominance fail:", e)
    if fg or dom:
        pack["mood_text"], pack["mood_html"] = mood_block(fg, dom)
    for sym, pair, name, bs in COINS:
        try:
            pack["coins"].append(build_coin(sym, pair, name, bs, out_dir))
            print(sym, "chart ban gayi.")
        except Exception as e:
            print(sym, "chart nahi ban saki:", e)
    if pack["coins"] or fg or dom:
        pack["audio_hi"] = audio_text(fg, dom, pack["coins"])
    return pack
