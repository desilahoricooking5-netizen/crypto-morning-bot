"""Email Resend ke zariye bhejta hai (Gmail App Password ki zaroorat nahi)."""
import html as htmllib
import json
import os
import sys
import urllib.error
import urllib.request
import base64
import datetime
import io
import zipfile

import report
import report_pretty

ATTACHMENT = None  # subah ki report ke liye audio (base64 MP3)
PACK = None        # market_pack.build_all() ka nateeja (3 coins ke charts, mood, tajziya)

BANNER = (
    '<div style="background:#312e81;color:#e0e7ff;border-radius:10px;padding:10px 14px;'
    'font-size:13px;margin:0 0 12px">&#128266; Khabron ki audio attach hai: '
    'subah-ki-khabrein.mp3 kholein aur play dabayein.</div>'
)
COIN_COLORS = {"BTC": "#f7931a", "ETH": "#8ea2ff", "SOL": "#14f195"}


def coin_card_html(c, inline=True):
    body = htmllib.escape(c["text"]).replace("\n", "<br>")
    if inline:
        img = ('<img src="cid:%s" alt="%s chart" width="100%%" '
               'style="width:100%%;border-radius:10px;display:block">' % (c["cid"], c["sym"]))
    else:
        img = ('<div style="color:#94a3b8;font-size:13px">Chart attachment '
               '(%s.png) mein hai.</div>' % c["cid"])
    color = COIN_COLORS.get(c["sym"], "#f7931a")
    return (
        '<table width="100%" cellpadding="0" cellspacing="0" bgcolor="#1e293b" '
        'style="background:#1e293b;border-radius:14px;margin-bottom:18px"><tr>'
        '<td style="padding:18px 20px">'
        '<div style="font-size:12px;letter-spacing:2px;color:' + color + ';font-weight:bold;'
        'margin-bottom:10px">' + htmllib.escape(c["name"].upper()) + ' CHART AUR TAJZIYA</div>'
        + img +
        '<div style="color:#f1f5f9;font-size:14px;line-height:1.6;margin-top:12px">'
        + body + '</div></td></tr></table>'
    )


def liq_card_html(c, inline=True):
    liq = c.get("liq")
    if not liq:
        return ""
    body = htmllib.escape(liq["text"]).replace("\n", "<br>")
    if inline:
        img = ('<img src="cid:%s" alt="%s liquidation chart" width="100%%" '
               'style="width:100%%;border-radius:10px;display:block">' % (liq["cid"], c["sym"]))
    else:
        img = ('<div style="color:#94a3b8;font-size:13px">Liquidation chart attachment '
               '(%s.png) mein hai.</div>' % liq["cid"])
    return (
        '<table width="100%" cellpadding="0" cellspacing="0" bgcolor="#1e293b" '
        'style="background:#1e293b;border-radius:14px;margin-bottom:18px"><tr>'
        '<td style="padding:18px 20px">'
        '<div style="font-size:12px;letter-spacing:2px;color:#ff9800;font-weight:bold;'
        'margin-bottom:10px">' + htmllib.escape(c["name"].upper()) + ' LIQUIDATION CHART</div>'
        + img +
        '<div style="color:#f1f5f9;font-size:14px;line-height:1.6;margin-top:12px">'
        + body + '</div></td></tr></table>'
    )


def frvp_cards_html(inline=True):
    out = ""
    for f in (PACK or {}).get("frvp", []):
        body = htmllib.escape(f["text"]).replace("\n", "<br>")
        if inline:
            img = ('<img src="cid:%s" alt="BTC %s FRVP" width="100%%" '
                   'style="width:100%%;border-radius:10px;display:block">' % (f["cid"], f["tf"]))
        else:
            img = ('<div style="color:#94a3b8;font-size:13px">Chart attachment '
                   '(%s.png) mein hai.</div>' % f["cid"])
        out += (
            '<table width="100%" cellpadding="0" cellspacing="0" bgcolor="#1e293b" '
            'style="background:#1e293b;border-radius:14px;margin-bottom:18px"><tr>'
            '<td style="padding:18px 20px">'
            '<div style="font-size:12px;letter-spacing:2px;color:#ffd166;font-weight:bold;'
            'margin-bottom:10px">BTC ' + htmllib.escape(f["tf"]) + ' FIXED RANGE VOLUME PROFILE</div>'
            + img +
            '<div style="color:#f1f5f9;font-size:14px;line-height:1.6;margin-top:12px">'
            + body + '</div></td></tr></table>'
        )
    return out


DOWNLOAD_NOTE = (
    '<table width="100%" cellpadding="0" cellspacing="0" bgcolor="#14532d" '
    'style="background:#14532d;border-radius:12px;margin-bottom:16px"><tr>'
    '<td style="padding:12px 16px;color:#dcfce7;font-size:13px;line-height:1.5">'
    '&#11015; <b>Charts download karne ke liye:</b> email ke neeche attachments dekhein. '
    'Har chart alag PNG file hai (tareekh ke saath), aur sab ek saath chahiye to '
    '<b>crypto-charts-...zip</b> file kholein. Phone par attachment par tap kar ke download karein.'
    '</td></tr></table>'
)


def insert_pack(html_body, inline=True):
    """Mood card aur coin charts pehle coin card se pehle lagata hai."""
    if not PACK:
        return html_body
    block = DOWNLOAD_NOTE + PACK.get("mood_html", "") + "".join(coin_card_html(c, inline) + liq_card_html(c, inline) + (frvp_cards_html(inline) if c["sym"] == "BTC" else "") for c in PACK.get("coins", []))
    if not block:
        return html_body
    i = html_body.find("border-left:6px solid")
    if i == -1:
        return html_body
    j = html_body.rfind("<table", 0, i)
    if j == -1:
        return html_body
    return html_body[:j] + block + html_body[j:]


def _post(key, payload):
    req = urllib.request.Request(
        "https://api.resend.com/emails",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": "Bearer " + key,
            "Content-Type": "application/json",
            "User-Agent": "crypto-morning-bot/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=90) as r:
        return r.status


def send_email(subject, html_body, text_body):
    key = os.environ["RESEND_API_KEY"].strip()
    to = os.environ["TO_EMAIL"].strip()
    if ATTACHMENT:
        html_body = html_body.replace("EK NAZAR MEIN</div>", "EK NAZAR MEIN</div>" + BANNER, 1)

    def build(inline):
        body = html_body
        text = text_body
        attachments = []
        if ATTACHMENT:
            attachments.append({"filename": "subah-ki-khabrein.mp3", "content": ATTACHMENT})
        if PACK and (PACK.get("coins") or PACK.get("mood_text")):
            body = insert_pack(body, inline)
            if PACK.get("mood_text"):
                text += "\n" + PACK["mood_text"] + "\n"
            for c in PACK.get("coins", []):
                text += "\n" + c["name"] + " tajziya:\n" + c["text"] + "\n"
                att = {"filename": c["cid"] + ".png", "content": c["png_b64"]}
                if inline:
                    att["content_id"] = c["cid"]
                attachments.append(att)
                liq = c.get("liq")
                if liq:
                    text += "\n" + c["name"] + " liquidation chart:\n" + liq["text"] + "\n"
                    att2 = {"filename": liq["cid"] + ".png", "content": liq["png_b64"]}
                    if inline:
                        att2["content_id"] = liq["cid"]
                    attachments.append(att2)
        if PACK:
            for f in PACK.get("frvp", []):
                text += "\nBTC " + f["tf"] + " Fixed Range Volume Profile:\n" + f["text"] + "\n"
                att3 = {"filename": f["cid"] + ".png", "content": f["png_b64"]}
                if inline:
                    att3["content_id"] = f["cid"]
                attachments.append(att3)
        stamp = datetime.date.today().isoformat()
        pngs = []
        for att in attachments:
            if att["filename"].endswith(".png"):
                att["filename"] = att["filename"][:-4] + "-" + stamp + ".png"
                pngs.append(att)
        if pngs:
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
                for att in pngs:
                    z.writestr(att["filename"], base64.b64decode(att["content"]))
            attachments.append({"filename": "crypto-charts-" + stamp + ".zip",
                                "content": base64.b64encode(buf.getvalue()).decode("ascii")})
        payload = {
            "from": "Crypto Bot <onboarding@resend.dev>",
            "to": [to],
            "subject": subject,
            "html": body,
            "text": text,
        }
        if attachments:
            payload["attachments"] = attachments
        return payload

    try:
        status = _post(key, build(True))
        print("Email bhej di gayi:", subject, status)
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        print("Resend error", e.code, detail)
        if PACK and e.code in (400, 422):
            # inline image support na ho to charts ko sirf attachment ki tarah bhejein
            status = _post(key, build(False))
            print("Email (charts attachment ke saath) bhej di gayi:", subject, status)
        else:
            raise


report.send_email = send_email

if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "morning"
    if mode == "morning":
        try:
            import market_pack

            PACK = market_pack.build_all(".")
            print("Market pack ban gaya:", [c["sym"] for c in PACK["coins"]])
        except Exception as e:  # pack fail ho to bhi report email ho jaye
            print("Market pack nahi ban saka, bina charts ke bhej rahe hain:", e)
            PACK = None
        if PACK is not None:
            try:
                import frvp

                PACK["frvp"] = frvp.build_all(".")
            except Exception as e:  # FRVP fail ho to baqi email phir bhi jaye
                print("FRVP nahi ban saka:", e)
        try:
            import audio

            if PACK and PACK.get("audio_hi"):
                _orig = audio.build_segments

                def _with_market():
                    segs = _orig()
                    return segs[:-2] + [("hi", "com", PACK["audio_hi"])] + segs[-2:]

                audio.build_segments = _with_market
            ATTACHMENT = audio.build_mp3_b64()
            print("Audio ban gayi.")
        except Exception as e:  # audio fail ho to bhi report email ho jaye
            print("Audio nahi ban saki, bina audio ke bhej rahe hain:", e)
    {"morning": report_pretty.morning, "alert": report.alert, "test": report.test}[mode]()
