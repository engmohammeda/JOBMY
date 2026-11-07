#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
قياس أمان الطباعة لكل السير.
يقيس موضع آخر عنصر (التذييل) من أعلى الصفحة بالمليمتر، ويكشف أي قصّ.
    python3 cv/measure_safe.py
الهدف: كل سيرة تنتهي عند ≤ 284 مم (منطقة أمان 13 مم على الأقل لأسفل A4).
"""
import glob
import os
import sys
import pathlib
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
SAFE = 284.0

def files():
    return sorted(glob.glob(os.path.join(HERE, "سير", "[0-9]*", "*.html")))

JS = """() => {
  const mm = 96/25.4;
  const sheet = document.querySelector('.sheet');
  const foot  = document.querySelector('.foot');
  const secs  = [...document.querySelectorAll('.sec')];
  const sb = sheet.getBoundingClientRect();
  const last = foot ? foot.getBoundingClientRect()
                    : secs[secs.length-1].getBoundingClientRect();
  const name = document.querySelector('.name');
  return {
    sheetH: sheet.offsetHeight/mm,
    scrollH: sheet.scrollHeight/mm,
    clipped: sheet.scrollHeight - sheet.clientHeight > 1,
    bottom: (last.bottom - sb.top)/mm,
    top:    (last.top - sb.top)/mm,
    fontSize: getComputedStyle(sheet).fontSize,
    nameSize: name ? getComputedStyle(name).fontSize : ''
  };
}"""

def main():
    rows = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 900, "height": 1400})
        for f in files():
            pg.goto(pathlib.Path(f).resolve().as_uri())
            pg.emulate_media(media="print")
            pg.wait_for_timeout(120)
            r = pg.evaluate(JS)
            rows.append((os.path.basename(f), r))
        b.close()

    worst = 0
    print(f"{'السيرة':46s} {'آخر عنصر':>10s} {'ارتفاع':>8s} {'حالة':>12s}")
    print("─" * 82)
    for name, r in rows:
        ok = r["bottom"] <= SAFE and not r.get("clipped")
        if r.get("clipped"):
            flag = "✘ فيض مقصوص"
        else:
            flag = "✔ آمنة" if ok else f"✘ تُقصّ +{r['bottom']-SAFE:.1f}"
        worst = max(worst, r["bottom"])
        print(f"{name[:44]:46s} {r['bottom']:9.1f}مم {r['sheetH']:7.1f}مم {flag:>12s}")
    print("─" * 82)
    print(f"أبعد عنصر في كل السير: {worst:.1f} مم · الحد المسموح {SAFE:.1f} مم · "
          f"الفراغ المتبقي {SAFE-worst:.1f} مم")
    return 0 if worst <= SAFE else 1

if __name__ == "__main__":
    sys.exit(main())
