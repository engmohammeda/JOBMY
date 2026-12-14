#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
مولّد خطابات التقديم (A4 · RTL) — بنفس هوية قالب «النخبة»، بلا متصفح.

يقرأ ملف بيانات (JSON) ويُخرج PDF جاهزًا للإرسال، مع تتبّع الصفحات تلقائيًا.

الاستخدام:
    python3 cv/build_letter.py --data=خطابات/بيانات-خطاب-خرائط-جوجل.json \
                               --out=خطابات/خطاب-خرائط-جوجل.pdf
"""
from __future__ import annotations

import json
import os
import sys

from reportlab.lib.pagesizes import A4
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

from build_pdf import Doc, _prepare_fonts, MM, shape  # noqa: E402

PW, PH = A4
INK = HexColor("#141E2B")
BODY = HexColor("#333F4E")
MUTED = HexColor("#6C7887")
HAIR = HexColor("#E4E9EF")
GOLD = HexColor("#B4874A")


def draw_letter(data, path, k=1.0):
    meta = data.get("meta", {})
    accent = HexColor(meta.get("accent", "#1B3A5C"))
    accent2 = HexColor(meta.get("accent2", "#B4874A"))

    d = Doc(path, {"meta": {}, "personal": {}}, k=k, draw=True)
    c = d.c
    c.setTitle(meta.get("title", "خطاب تقديم"))
    c.setAuthor(data.get("sender", {}).get("name", ""))

    left = 22 * MM
    right = PW - 22 * MM
    width = right - left

    # شريط جانبي مزدوج اللون (يمين الصفحة في RTL)
    bar = 2.2 * MM
    x = PW - bar
    split = PH * 0.55
    c.setFillColor(accent)
    c.rect(x, split, bar, PH - split, stroke=0, fill=1)
    c.setFillColor(accent2)
    c.rect(x, 0, bar, split, stroke=0, fill=1)

    y = PH - 20 * MM

    # ---------- المرسل ----------
    s = data["sender"]
    name_size = 15 * k
    y -= name_size
    d.text_right(right, y, s["name"], "B", name_size, INK)
    y -= 6.2 * MM * k
    d.text_right(right, y, s.get("role", ""), "M", 9.2 * k, accent)
    y -= 5.4 * MM * k
    contact = "   ·   ".join([c_ for c_ in s.get("contact", []) if c_])
    for ln in d.wrap(contact, "R", 8.2 * k, width):
        d.text_right(right, y, ln, "R", 8.2 * k, MUTED)
        y -= 4.4 * MM * k
    y -= 2 * MM * k
    c.setStrokeColor(HAIR)
    c.setLineWidth(0.35 * MM)
    c.line(left, y, right, y)
    y -= 8 * MM * k

    # ---------- التاريخ والمستلم ----------
    d.text_left(left, y, data.get("date", ""), "R", 8.6 * k, MUTED)
    y -= 7 * MM * k
    for ln in data.get("recipient", []):
        d.text_right(right, y, ln, "SB" if ln == data["recipient"][0] else "R", 9 * k, BODY)
        y -= 5 * MM * k

    # ---------- الموضوع ----------
    y -= 3 * MM * k
    subject = data.get("subject", "")
    for ln in d.wrap(subject, "SB", 9.6 * k, width):
        d.text_right(right, y, ln, "SB", 9.6 * k, INK)
        y -= 5.6 * MM * k
    y -= 2.5 * MM * k

    # ---------- التحية ----------
    d.text_right(right, y, data.get("salutation", ""), "M", 9.4 * k, INK)
    y -= 7 * MM * k

    # ---------- جسم الخطاب ----------
    body_size = 10.1 * k
    lead = 1.72
    for par in data.get("body", []):
        for ln in d.wrap(par, "R", body_size, width):
            if y < 30 * MM:
                c.showPage()
                # إعادة الشريط على الصفحة الجديدة
                c.setFillColor(accent)
                c.rect(x, split, bar, PH - split, stroke=0, fill=1)
                c.setFillColor(accent2)
                c.rect(x, 0, bar, split, stroke=0, fill=1)
                y = PH - 22 * MM
            d.text_right(right, y, ln, "R", body_size, BODY)
            y -= body_size * lead
        y -= 5.2 * MM * k

    # ---------- الخاتمة ----------
    y -= 3 * MM * k
    d.text_right(right, y, data.get("closing", ""), "R", 9.4 * k, BODY)
    y -= 12 * MM * k
    d.text_right(right, y, data.get("signature", ""), "B", 11.6 * k, INK)
    y -= 5 * MM * k
    d.text_right(right, y, data.get("signatureNote", ""), "R", 8.4 * k, MUTED)

    # ---------- التذييل ----------
    d.text_left(left, 16 * MM, data.get("footerNote", ""), "R", 7.2 * k, MUTED)

    c.showPage()
    c.save()
    return path


def main(argv):
    data_path = None
    out = None
    for a in argv:
        if a.startswith("--data="):
            data_path = a.split("=", 1)[1]
        elif a.startswith("--out="):
            out = a.split("=", 1)[1]
    if not data_path:
        print("usage: build_letter.py --data=<json> [--out=<pdf>]", file=sys.stderr)
        return 2

    data_path = data_path if os.path.isabs(data_path) else os.path.join(ROOT, data_path)
    with open(data_path, encoding="utf-8") as fh:
        data = json.load(fh)

    out = out or os.path.join(ROOT, "خطابات", f'{data.get("meta", {}).get("fileBase", "letter")}.pdf')
    if not os.path.isabs(out):
        out = os.path.join(ROOT, out)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)

    _prepare_fonts()
    draw_letter(data, out, k=1.0)
    print("PDF  →", out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
