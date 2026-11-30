"""
Fixed Range Volume Profile (FRVP) - sirf BTC, 1D aur 4H charts.
Free Kraken data, bina AI ke. Range ka shuru "auto" hota hai: pichle `lookback`
candles ka sab se ooncha high (yani "top se ab tak").
"""
import base64
import os

import numpy as np
import pandas as pd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

import btc_chart as C

# (label, kraken interval minutes, range shuru kitni candles pehle ke high se, min candles dikhane ke liye)
TIMEFRAMES = [
    ("1D", 1440, 365, 130),
    ("4H", 240, 180, 170),
]
VA_PCT = 0.70


# ----------------------------------------------------------------- profile
def frvp_profile(d, bins=70, va_pct=VA_PCT):
    """Range ke candles par volume profile. Har candle ka volume uski high-low range mein baanta jata hai."""
    lo, hi = float(d["low"].min()), float(d["high"].max())
    edges = np.linspace(lo, hi, bins + 1)
    mids = (edges[:-1] + edges[1:]) / 2
    vol = np.zeros(bins)
    for h_, l_, v_ in zip(d["high"].values, d["low"].values, d["volume"].values):
        if h_ <= l_:
            k = min(max(int(np.searchsorted(edges, h_, side="right")) - 1, 0), bins - 1)
            vol[k] += v_
            continue
        i0 = max(int(np.searchsorted(edges, l_, side="right")) - 1, 0)
        i1 = min(int(np.searchsorted(edges, h_, side="left")), bins)
        for k in range(i0, i1):
            ov = min(h_, edges[k + 1]) - max(l_, edges[k])
            if ov > 0:
                vol[k] += v_ * ov / (h_ - l_)
    poc_i = int(np.argmax(vol))
    total = vol.sum()
    lo_i = hi_i = poc_i
    area = vol[poc_i]
    while area < va_pct * total and (lo_i > 0 or hi_i < bins - 1):
        up = vol[hi_i + 1] if hi_i < bins - 1 else -1
        dn = vol[lo_i - 1] if lo_i > 0 else -1
        if up >= dn:
            hi_i += 1
            area += vol[hi_i]
        else:
            lo_i -= 1
            area += vol[lo_i]
    # HVN / LVN: smoothed vol ke local peaks aur valleys
    sm = np.convolve(vol, np.ones(3) / 3, mode="same")
    hvn, lvn = [], []
    for i in range(2, bins - 2):
        if sm[i] >= sm[i - 1] and sm[i] >= sm[i + 1] and sm[i] > 0.55 * sm.max() and abs(i - poc_i) > 4:
            hvn.append(i)
        if sm[i] <= sm[i - 1] and sm[i] <= sm[i + 1] and sm[i] < 0.45 * sm.max() and lo_i <= i <= hi_i:
            lvn.append(i)
    hvn = sorted(hvn, key=lambda i: -sm[i])[:2]
    lvn = sorted(lvn, key=lambda i: sm[i])[:2]
    return {"mids": mids, "vol": vol, "edges": edges, "poc": float(mids[poc_i]),
            "val": float(edges[lo_i]), "vah": float(edges[hi_i + 1]),
            "poc_i": poc_i, "lo_i": lo_i, "hi_i": hi_i,
            "hvn": [float(mids[i]) for i in hvn], "lvn": [float(mids[i]) for i in lvn]}


def auto_anchor(df, lookback):
    """Pichle `lookback` candles ka sab se ooncha high: range yahan se shuru."""
    n = len(df)
    start = max(n - lookback, 0)
    return start + int(np.argmax(df["high"].values[start:]))


# ---------------------------------------------------------------- analysis
def frvp_text(tf, df, anchor, prof):
    p = float(df["close"].iloc[-1])
    n_range = len(df) - anchor
    unit = "din" if tf == "1D" else "candles (4 ghante ki)"
    adate = pd.Timestamp(df["date"].iloc[anchor]).strftime("%d %b %Y")
    ahigh = float(df["high"].iloc[anchor])
    poc, vah, val = prof["poc"], prof["vah"], prof["val"]
    if p > vah:
        where = "value area ke UPAR hai (buyers ka control; agar yahan tik jaye to naya tawazun upar ban sakta hai)"
    elif p < val:
        where = "value area ke NEECHE hai (sellers ka control; qeemat 'sasti' zone mein hai, jahan se ya to wapsi ya aur giravat dono mumkin hain)"
    else:
        where = "value area ke ANDAR hai (market tawazun mein hai)"
    lines = [
        f"{tf} Fixed Range Volume Profile: range {adate} ke high ({C.fmt(ahigh)}) se ab tak, yani {n_range} {unit}.",
        f"POC (sab se zyada volume ki qeemat): {C.fmt(poc)}. Value area (70% volume): {C.fmt(val)} se {C.fmt(vah)}.",
        f"{'Kal ki close' if tf == '1D' else 'Aakhri band 4 ghante ki candle ki close'} {C.fmt(p)} hai, jo {where}.",
    ]
    if prof["hvn"]:
        lines.append("HVN (zyada volume wali satah, jahan qeemat ruk sakti hai ya support/resistance banta hai): "
                     + ", ".join(C.fmt(v) for v in sorted(prof["hvn"])) + ".")
    if prof["lvn"]:
        lines.append("LVN (kam volume wali satah, jahan se qeemat tezi se guzar sakti hai): "
                     + ", ".join(C.fmt(v) for v in sorted(prof["lvn"])) + ".")
    lines += [
        "",
        "Matlab (seedhi zubaan mein):",
        "- POC ek 'magnet' ki tarah kaam karta hai: qeemat aksar doori ke baad wapas isi ke aas paas aati hai.",
        "- Value area ke andar market tawazun mein hoti hai. VAH ke upar band hona buyers ki taqat, VAL ke neeche band hona sellers ki taqat dikhata hai.",
        "- Aage ke imkanaat (andaza nahi, sirf 'agar...to'):",
    ]
    if p < val:
        lines.append(f"  1) Agar qeemat VAL ({C.fmt(val)}) ke upar wapas band ho, to POC ({C.fmt(poc)}) ki taraf wapsi ka imkan banta hai.")
        lines.append(f"  2) Agar VAL ke neeche rahe, to giravat jaari rehne ka imkan hai; neeche ka agla volume-support is profile ke andar nahi, is liye EMAs aur liquidation chart bhi dekhein.")
    elif p > vah:
        lines.append(f"  1) Agar qeemat VAH ({C.fmt(vah)}) ke upar tikti hai, to upar ka naya tawazun banne ka imkan hai.")
        lines.append(f"  2) Agar wapas VAH ke andar aa jaye, to POC ({C.fmt(poc)}) ki taraf ka safar mumkin hai.")
    else:
        lines.append(f"  1) Agar qeemat VAH ({C.fmt(vah)}) ke upar band ho, to buyers ke haq mein jhukao hai.")
        lines.append(f"  2) Agar VAL ({C.fmt(val)}) ke neeche band ho, to sellers ke haq mein jhukao hai.")
        lines.append(f"  3) Agar andar hi rahe, to POC ({C.fmt(poc)}) ke gird range-bound rehne ka imkan hai.")
    lines += ["", "Ye maloomat hai, trading ka mashwara nahi. Range ka shuru khud ba khud chuna gaya hai (pichle high se)."]
    return "\n".join(lines)


# -------------------------------------------------------------------- plot
def plot_frvp(df, tf, anchor, prof, path, min_show):
    d_all = C.add_indicators(df)
    n = len(d_all)
    show = min(max(n - anchor + 20, min_show), n)
    start = n - show
    d = d_all.iloc[start:].reset_index(drop=True)
    x = np.arange(len(d))
    a_rel = anchor - start
    price = float(d["close"].iloc[-1])

    fig = plt.figure(figsize=(14, 9), facecolor=C.BG)
    gs = fig.add_gridspec(2, 2, width_ratios=[5.2, 1.5], height_ratios=[4, 1], hspace=0.04, wspace=0.03,
                          left=0.06, right=0.97, top=0.90, bottom=0.07)
    ax = fig.add_subplot(gs[0, 0], facecolor=C.PANEL)
    axv = fig.add_subplot(gs[1, 0], facecolor=C.PANEL, sharex=ax)
    axp = fig.add_subplot(gs[0, 1], facecolor=C.PANEL, sharey=ax)
    axk = fig.add_subplot(gs[1, 1], facecolor=C.PANEL)

    # range shade + anchor
    ax.axvspan(a_rel - 0.5, len(d), color="white", alpha=0.035, zorder=0)
    ax.axvline(a_rel, color="#ffd166", linewidth=1.0, linestyle=(0, (4, 4)), alpha=0.8, zorder=2)

    # candles
    for i, r in d.iterrows():
        c = C.UP if r["close"] >= r["open"] else C.DOWN
        ax.vlines(i, r["low"], r["high"], color=c, linewidth=0.9, zorder=3)
        ax.add_patch(Rectangle((i - 0.32, min(r["open"], r["close"])), 0.64,
                               max(abs(r["close"] - r["open"]), price * 0.0003),
                               facecolor=c, edgecolor=c, zorder=4))
    for k, col in C.EMA_COLORS.items():
        ax.plot(x, d[f"ema{k}"], color=col, linewidth=1.5 if k in (50, 200) else 1.1, label=f"EMA {k}", zorder=5)

    # profile lines on main chart
    ax.axhline(prof["poc"], color="#ffd166", linewidth=1.6, zorder=2)
    for v, nm in ((prof["vah"], "VAH"), (prof["val"], "VAL")):
        ax.axhline(v, color="#4dd0e1", linewidth=1.1, linestyle=(0, (5, 3)), zorder=2)
    ax.axhspan(prof["val"], prof["vah"], color="#4dd0e1", alpha=0.06, zorder=1)
    xr = len(d) + 11
    ax.text(xr, prof["poc"], f"POC {C.fmt(prof['poc'])}", color="#ffd166", fontsize=8.5, va="bottom", ha="right")
    ax.text(xr, prof["vah"], f"VAH {C.fmt(prof['vah'])}", color="#4dd0e1", fontsize=8.5, va="bottom", ha="right")
    ax.text(xr, prof["val"], f"VAL {C.fmt(prof['val'])}", color="#4dd0e1", fontsize=8.5, va="top", ha="right")
    for v in prof["hvn"]:
        ax.axhline(v, color="#9ccc65", linewidth=0.8, linestyle=(0, (1, 3)), alpha=0.8, zorder=2)
        ax.text(1, v, f"HVN {C.fmt(v)}", color="#9ccc65", fontsize=7.5, va="bottom", ha="left")
    for v in prof["lvn"]:
        ax.axhline(v, color="#ff8a65", linewidth=0.8, linestyle=(0, (1, 3)), alpha=0.8, zorder=2)
        ax.text(1, v, f"LVN {C.fmt(v)}", color="#ff8a65", fontsize=7.5, va="top", ha="left")
    ax.annotate(f"Range shuru\n{C.fmt(df['high'].iloc[anchor])}", (a_rel, float(df["high"].iloc[anchor])),
                xytext=(10, -34), textcoords="offset points", color="#ffd166", fontsize=8,
                arrowprops=dict(arrowstyle="-", color="#ffd166", lw=0.8), zorder=9)

    # price tag
    ax.axhline(price, color="white", linewidth=0.8, alpha=0.5, zorder=2)
    ax.annotate(f" {C.fmt(price)} ", (len(d) - 1, price), xytext=(6, 0), textcoords="offset points",
                color="black", fontsize=9, fontweight="bold",
                bbox=dict(boxstyle="round,pad=0.25", facecolor="white", edgecolor="none"))

    # profile histogram (right)
    mids, vol, edges = prof["mids"], prof["vol"], prof["edges"]
    h = (edges[1] - edges[0]) * 0.9
    cols = []
    for i in range(len(mids)):
        if i == prof["poc_i"]:
            cols.append("#ffd166")
        elif prof["lo_i"] <= i <= prof["hi_i"]:
            cols.append("#4a7fd4")
        else:
            cols.append("#3a4560")
    axp.barh(mids, vol, height=h, color=cols, alpha=0.95)
    axp.axhline(prof["poc"], color="#ffd166", linewidth=1.2)
    axp.set_title("Fixed Range Volume Profile", color=C.TEXT, fontsize=8.5, pad=3)

    # volume bars
    axv.bar(x, d["volume"], color=[C.UP if c >= o else C.DOWN for c, o in zip(d["close"], d["open"])],
            width=0.7, alpha=0.75)
    axv.set_ylabel("Volume", color=C.TEXT, fontsize=8)

    # key panel
    axk.set_xticks([])
    axk.set_yticks([])
    for sp in axk.spines.values():
        sp.set_color(C.GRID)
    if price > prof["vah"]:
        loc = "VA ke UPAR"
    elif price < prof["val"]:
        loc = "VA ke NEECHE"
    else:
        loc = "VA ke ANDAR"
    rows = [("VAH", prof["vah"], "#4dd0e1"), ("POC", prof["poc"], "#ffd166"), ("VAL", prof["val"], "#4dd0e1"),
            ("Qeemat", price, "white")]
    y0 = 0.86
    for nm, v, col in rows:
        axk.text(0.06, y0, nm, color=col, fontsize=8, transform=axk.transAxes, va="center")
        axk.text(0.94, y0, C.fmt(v), color=col, fontsize=8, transform=axk.transAxes, va="center", ha="right")
        y0 -= 0.2
    axk.text(0.06, 0.06, loc, color="#ffd166", fontsize=8, transform=axk.transAxes, va="center")

    for a in (ax, axv, axp):
        a.tick_params(colors=C.TEXT, labelsize=8)
        for s in a.spines.values():
            s.set_color(C.GRID)
        a.grid(color=C.GRID, linewidth=0.5, alpha=0.7)
    plt.setp(ax.get_xticklabels(), visible=False)
    plt.setp(axp.get_yticklabels(), visible=False)
    plt.setp(axp.get_xticklabels(), visible=False)
    ax.set_xlim(-1, len(d) + 12)
    ymax = float(d["high"].max())
    ymin = float(d["low"].min())
    for k in (100, 200):
        v = float(d[f"ema{k}"].iloc[-1])
        if abs(v / price - 1) < 0.25:
            ymax, ymin = max(ymax, v), min(ymin, v)
    pad = (ymax - ymin) * 0.07
    ax.set_ylim(ymin - pad, ymax + pad)
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v_, _: C.fmt(v_)))
    step = max(len(d) // 8, 1)
    ticks = list(range(0, len(d), step))
    fmt_d = "%d %b" if tf == "1D" else "%d %b %H:%M"
    axv.set_xticks(ticks)
    axv.set_xticklabels([pd.Timestamp(d["date"].iloc[i]).strftime(fmt_d) for i in ticks], color=C.TEXT, fontsize=8)
    leg = ax.legend(loc="upper left", ncol=4, fontsize=8, facecolor=C.PANEL, edgecolor=C.GRID)
    for t in leg.get_texts():
        t.set_color(C.TEXT)

    fig.text(0.06, 0.945, f"Bitcoin (BTC/USD)  {tf}  -  Fixed Range Volume Profile", color="white", fontsize=17,
             fontweight="bold")
    last_date = pd.Timestamp(d["date"].iloc[-1]).strftime("%d %b %Y %H:%M")
    adate = pd.Timestamp(df["date"].iloc[anchor]).strftime("%d %b %Y")
    fig.text(0.06, 0.915, f"Range: {adate} ke high se ab tak  |  aakhri band candle (UTC): {last_date}  |  "
             "POC = sab se zyada volume, VA = 70% volume, HVN/LVN = zyada/kam volume", color="#a9b4c8", fontsize=9)
    fig.text(0.97, 0.012, "Maloomat hai, mashwara nahi. Lagging indicators.", color="#7a8599", fontsize=7.5, ha="right")
    fig.savefig(path, dpi=130, facecolor=C.BG)
    plt.close(fig)


# ---------------------------------------------------------------- build all
def build_all(out_dir=".", pair="XBTUSD"):
    out = []
    for tf, interval, lookback, min_show in TIMEFRAMES:
        try:
            df = C.fetch_candles(pair, interval=interval)
            if len(df) < 260:
                raise RuntimeError(f"{tf}: kam candles ({len(df)})")
            anchor = auto_anchor(df, lookback)
            prof = frvp_profile(df.iloc[anchor:].reset_index(drop=True))
            path = os.path.join(out_dir, f"btc-frvp-{tf.lower()}.png")
            plot_frvp(df, tf, anchor, prof, path, min_show)
            with open(path, "rb") as f:
                b64 = base64.b64encode(f.read()).decode("ascii")
            out.append({"tf": tf, "cid": f"btc-frvp-{tf.lower()}", "png_b64": b64,
                        "text": frvp_text(tf, df, anchor, prof)})
            print("BTC", tf, "FRVP chart ban gayi.")
        except Exception as e:
            print("BTC", tf, "FRVP chart nahi ban saki:", e)
    return out
