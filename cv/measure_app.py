#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
حارس الصفحة الواحدة — لتطبيق «سيرتي»
يفتح التطبيق على 8080 ويقيس كل القوالب: هل تتجاوز صفحة A4 واحدة؟
    python3 cv/measure_app.py
يفشل (exit 1) إذا أي قالب تجاوز 297 مم أو اقترب تذييله من حافة الطباعة.
"""
import sys
from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8080/"
MAX_H = 297.6      # أقصى ارتفاع مسموح
SAFE_BOTTOM = 290  # أقصى موضع لآخر نص (منطقة أمان للطباعة)

JS = """() => {
  const mm = 96/25.4, out = [], list = window.CV_PRESETS || [];
  const box = document.createElement('div');
  box.style.cssText = 'position:absolute;top:0;left:-9999px;width:210mm';
  document.body.appendChild(box);
  list.forEach((raw, i) => {
    try {
      box.innerHTML = window.CV.renderCv(raw);
      const page = box.querySelector('.cv-page') || box.firstElementChild;
      const pr = page.getBoundingClientRect();
      let el = page; while (el.lastElementChild) el = el.lastElementChild;
      out.push({ i, name: raw.name, h: +(pr.height/mm).toFixed(1),
                 last: +((el.getBoundingClientRect().bottom - pr.top)/mm).toFixed(1) });
    } catch (e) { out.push({ i, name: raw.name, err: String(e).slice(0, 80) }); }
  });
  box.remove();
  return out;
}"""


def main():
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1000, "height": 1400})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(URL, wait_until="networkidle")
        pg.wait_for_timeout(1800)
        res = pg.evaluate(JS)
        n = pg.evaluate("window.Sirati ? window.Sirati.getCvs().length : -1")
        b.close()

    bad = [r for r in res if "err" in r or r["h"] > MAX_H or r["last"] > SAFE_BOTTOM]
    print(f"{'القالب':42s} {'ارتفاع':>8s} {'آخر نص':>8s}")
    print("─" * 66)
    for r in res:
        if "err" in r:
            print(f"{r['name'][:40]:42s} خطأ: {r['err']}")
        else:
            ok = r["h"] <= MAX_H and r["last"] <= SAFE_BOTTOM
            print(f"{r['name'][:40]:42s} {r['h']:7.1f}م {r['last']:7.1f}م {'✔' if ok else '✘'}")
    print("─" * 66)
    print(f"القوالب: {len(res)} · التي تجاوزت: {len(bad)} · السير المستوردة: {n} · أخطاء JS: {len(errs)}")
    return 0 if not bad and not errs else 1


if __name__ == "__main__":
    sys.exit(main())
