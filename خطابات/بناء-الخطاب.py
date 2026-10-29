#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""مولّد خطابات التقديم — قالب احترافي A4 مع خط مضمّن (يعمل بلا إنترنت)."""
import base64, json, os, sys, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)   # جذر المستودع
FONT_DIR = os.path.join(ROOT, "fonts", "plex")


def fonts_css(weights=(400, 500, 600, 700)):
    out = []
    for w in weights:
        path = os.path.join(FONT_DIR, f"plex-ar-{w}-latin.woff2")
        if not os.path.exists(path):
            continue
        b64 = base64.b64encode(open(path, "rb").read()).decode()
        out.append(
            "@font-face{font-family:'PlexAr';font-style:normal;font-weight:%d;"
            "font-display:block;src:url(data:font/woff2;base64,%s) format('woff2');}" % (w, b64)
        )
    return "\n".join(out)


def esc(s):
    return (str(s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def build(d):
    L = d["labels"]
    body = "".join(f"<p>{esc(p)}</p>" if p else "<p class='sp'></p>" for p in d["body"])
    return f"""<!doctype html>
<html lang="{d['lang']}" dir="ltr">
<head>
<meta charset="utf-8">
<title>{esc(d['title'])}</title>
<style>{fonts_css()}</style>
<style>
@page{{size:A4;margin:0}}
*{{box-sizing:border-box}}
html,body{{margin:0;padding:0;background:#eef1f5}}
body{{font-family:'PlexAr','Segoe UI',Arial,sans-serif;color:#22282f;-webkit-font-smoothing:antialiased}}
.sheet{{
  width:210mm;min-height:297mm;margin:0 auto;padding:13mm 20mm 11mm 20mm;background:#fff;position:relative;
  font-size:9.5pt;line-height:1.42;
}}
.sheet::before{{content:"";position:absolute;inset-block:0;left:0;width:2.6mm;
  background:linear-gradient(180deg,#1E4436 0%,#1E4436 55%,#A9812F 55%,#A9812F 100%)}}

/* ---- sender ---- */
.sender{{margin-bottom:4.5mm}}
.sender .nm{{font-size:14pt;font-weight:700;color:#16261F;letter-spacing:-.2pt;line-height:1.2}}
.sender .rl{{font-size:9.2pt;color:#4a564f;margin-top:1.2mm}}
.sender .ct{{font-size:8.7pt;color:#5c6a63;margin-top:2.2mm;line-height:1.5}}
.sender .ct span{{margin-right:4.5mm}}

/* ---- recipient ---- */
.to{{font-size:9.3pt;line-height:1.34;margin-bottom:3.2mm;color:#2a3238}}
.to b{{color:#16261F}}

/* ---- date ---- */
.date{{text-align:right;font-size:9.1pt;color:#4a564f;margin-bottom:3mm}}

/* ---- subject ---- */
.subject{{font-size:10.3pt;font-weight:700;color:#16261F;margin-bottom:4mm;line-height:1.3;
  border-left:3px solid #A9812F;padding-left:4mm}}

/* ---- body ---- */
p{{margin:0 0 2.1mm;text-align:justify;hyphens:auto}}
p.sp{{margin:0 0 1.6mm}}
.salut{{margin-bottom:2.8mm!important}}

/* ---- signature ---- */
.sign{{margin-top:4mm;font-size:9.5pt}}
.sign .gr{{margin-top:5mm;font-size:10.2pt;font-weight:600;color:#16261F}}
.sign .role{{font-size:9pt;color:#5c6a63;margin-top:.8mm}}
.enc{{margin-top:3mm;font-size:8.2pt;color:#8b9791;padding-top:0}}

/* ---- footer ---- */
.foot{{position:static;margin-top:4mm;left:20mm;right:20mm;bottom:7mm;font-size:7.6pt;color:#8b9791;
  border-top:.25mm solid #ecefee;padding-top:2mm;display:flex;justify-content:space-between}}

.toolbar{{position:fixed;top:14px;right:14px;display:flex;gap:8px}}
.toolbar button{{font:inherit;font-size:12px;padding:7px 14px;border-radius:8px;border:1px solid #cbd5cf;
  background:#fff;cursor:pointer}}
.toolbar button.primary{{background:#1E4436;color:#fff;border-color:#1E4436}}
@media print{{
  html,body{{background:#fff}}
  .toolbar{{display:none}}
  .sheet{{margin:0;box-shadow:none}}
}}
</style>
</head>
<body>
<main class="sheet">
  <div class="sender">
    <div class="nm">{esc(d['name'])}</div>
    <div class="rl">{esc(d['role_line'])}</div>
    <div class="ct"><span>{esc(d['city'])}</span><span>{esc(d['phone'])}</span><span>{esc(d['email'])}</span></div>
  </div>

  <div class="to">{d['to_html']}</div>

  <div class="date">{esc(d['date'])}</div>

  <div class="subject">{esc(d['subject'])}</div>

  <p class="salut">{esc(d['salutation'])}</p>

  {body}

  <div class="sign">
    <div>{esc(d['closing'])}</div>
    <div class="gr">{esc(d['signature'])}</div>
    <div class="role">{esc(d['role_line'])}</div>
  </div>

  <div class="enc">{esc(d['enclosure'])}</div>
  <div class="foot"><span>{esc(d['foot_left'])}</span><span>{esc(d['foot_right'])}</span></div>
</main>
<div class="toolbar"><button class="primary" onclick="window.print()">{esc(L['print'])}</button></div>
</body>
</html>"""


def main():
    data_path = sys.argv[1]
    out_base = sys.argv[2]
    d = json.load(open(data_path, encoding="utf-8"))
    html = build(d)
    html_path = os.path.join(HERE, out_base + ".html")
    open(html_path, "w", encoding="utf-8").write(html)
    print("HTML →", html_path)

    from playwright.sync_api import sync_playwright
    pdf_path = os.path.join(HERE, out_base + ".pdf")
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        pg = b.new_page()
        pg.goto("file://" + html_path)
        pg.emulate_media(media="print")
        pg.pdf(path=pdf_path, format="A4", print_background=True, prefer_css_page_size=True)
        b.close()
    print("PDF  →", pdf_path)


if __name__ == "__main__":
    main()
