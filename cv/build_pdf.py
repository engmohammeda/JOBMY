#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
سيرتي — مولّد PDF لقالب «النخبة» بدون متصفح.

يبني نفس هوية قالب «النخبة» (cv/elite/cv.css) باستخدام reportlab فقط:
شريط جانبي مزدوج اللون، عناوين أقسام مرقّمة، خطوط شعرية، شرائح مهارات،
وتشكيل عربي صحيح (arabic_reshaper + python-bidi) مع خط IBM Plex Sans Arabic.

لماذا هذا الملف؟ لأن build_elite.py يعتمد على Playwright/Chromium لتوليد PDF،
وهي غير متوفرة في كل بيئة. هذا الملف يعمل في أي بيئة فيها:
    pip install reportlab arabic-reshaper python-bidi fonttools brotli

الاستخدام:
    python3 cv/build_pdf.py                                   # السيرة الافتراضية
    python3 cv/build_pdf.py --data=cv/بيانات/خرائط-جوجل.json \
                            --out=cv/سير/11-خرائط-جوجل/محمد-البخيتي-خرائط-جوجل.pdf

يتبع تلقائيًا: يحاول أعلى «مقياس» يجعل السيرة في صفحة A4 واحدة.
"""
from __future__ import annotations

import io
import json
import os
import sys
from functools import lru_cache

import arabic_reshaper
from bidi.algorithm import get_display
from fontTools.merge import Merger
from fontTools.ttLib import TTFont
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont as RLTTFont
from reportlab.pdfgen import canvas

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

MM = 72.0 / 25.4
PW, PH = A4
PAGE_W, PAGE_H = PW, PH

# ----------------------------------------------------------------------------
# الألوان — مطابقة لمتغيّرات cv.css
# ----------------------------------------------------------------------------
INK = HexColor("#141E2B")
BODY = HexColor("#333F4E")
MUTED = HexColor("#6C7887")
HAIR = HexColor("#E4E9EF")
HAIR_STRONG = HexColor("#D3DBE4")
SOFT = HexColor("#F5F8FB")
CHIP_BORDER = HexColor("#E6EDF4")
WHITE = HexColor("#FFFFFF")

FONT_DIR = os.path.join(ROOT, "fonts", "plex")
CACHE_DIR = os.path.join(HERE, ".fonts-cache")

WEIGHTS = {"R": 400, "M": 500, "SB": 600, "B": 700}


# ----------------------------------------------------------------------------
# الخطوط: دمج مجموعة العربية مع مجموعة اللاتينية/الأرقام في ملف TTF واحد
# ----------------------------------------------------------------------------
def _prepare_fonts() -> None:
    os.makedirs(CACHE_DIR, exist_ok=True)
    for key, weight in WEIGHTS.items():
        out = os.path.join(CACHE_DIR, f"plex-{weight}.ttf")
        if os.path.exists(out) and os.path.getsize(out) > 10000:
            pdfmetrics.registerFont(RLTTFont(key, out))
            continue

        def load(path):
            f = TTFont(path)
            f.flavor = None
            buf = io.BytesIO()
            f.save(buf)
            buf.seek(0)
            return TTFont(buf)

        ar = load(os.path.join(FONT_DIR, f"plex-ar-{weight}-arabic.woff2"))
        lat = load(os.path.join(FONT_DIR, f"plex-ar-{weight}-latin.woff2"))
        merged = Merger().merge([ar, lat])
        merged.save(out)
        pdfmetrics.registerFont(RLTTFont(key, out))


# ----------------------------------------------------------------------------
# التشكيل العربي
# ----------------------------------------------------------------------------
_BIDI_CTRL = "\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"


def _reshape(txt: str) -> str:
    return arabic_reshaper.reshape(txt)


@lru_cache(maxsize=8192)
def shape(txt: str) -> str:
    """يحوّل النص المنطقي إلى نص بصري جاهز للرسم."""
    if not txt:
        return ""
    out = get_display(_reshape(txt))
    return "".join(ch for ch in out if ch not in _BIDI_CTRL)


def L(txt: str) -> str:
    """نص لاتيني/رقمي يُرسم كما هو (بلا تشكيل)."""
    return txt or ""


# ----------------------------------------------------------------------------
# محرّك الرسم
# ----------------------------------------------------------------------------
class Doc:
    def __init__(self, path, data, k=1.0, draw=True):
        self.path = path
        self.data = {**data}
        self.k = k
        self.draw_on = draw
        self.c = canvas.Canvas(path, pagesize=A4) if draw else None
        self.right = PAGE_W - 16 * MM
        self.left = 16 * MM
        self.width = self.right - self.left
        self.top = PAGE_H - 11 * MM
        self.bottom = 14 * MM
        self.y = self.top
        self.page = 1
        self.max_y_used = self.top
        if draw:
            meta = data.get("meta", {})
            self.c.setTitle(meta.get("title", "CV"))
            self.c.setAuthor(data["personal"].get("fullName", ""))
            self.c.setSubject("سيرة ذاتية — أخصائي خرائط جوجل والظهور المحلي")
            self.c.setKeywords(
                "Google Maps, Google Business Profile, Local SEO, إدارة التقييمات, خرائط جوجل"
            )
            self.c.setCreator("سيرتي — cv/build_pdf.py")

    # ---------------- primitives ----------------
    def fs(self, pt):
        return pt * self.k

    def w(self, txt, font, size, tracking=0.0):
        s = shape(txt)
        base = pdfmetrics.stringWidth(s, font, size)
        return base + tracking * max(len(s) - 1, 0)

    def _set(self, font, size, color):
        if not self.draw_on:
            return None
        self.c.setFont(font, size)
        self.c.setFillColor(color)
        return self.c

    def _text_at(self, align, x, y, txt, font, size, color, tracking=0.0, raw=False):
        """يرسم نصًا مع محاذاة ودعم تباعد حروف (letter-spacing).

        التباعد يُنفَّذ حرفًا بحرف (لا عبر Tc) لأن حالة Tc في PDF تستمر بعد
        انتهاء كتلة النص فتفسد كل ما يُرسم بعدها.
        """
        if not self.draw_on:
            return
        s = txt if raw else shape(txt)
        if tracking:
            widths = [pdfmetrics.stringWidth(ch, font, size) for ch in s]
            total = sum(widths) + tracking * max(len(s) - 1, 0)
        else:
            total = pdfmetrics.stringWidth(s, font, size)
        x0 = x - total if align == "right" else (x - total / 2 if align == "center" else x)
        self.c.setFillColor(color)
        self.c.setFont(font, size)
        if tracking:
            cx = x0
            for ch, cw in zip(s, widths):
                self.c.drawString(cx, y, ch)
                cx += cw + tracking
        else:
            self.c.drawString(x0, y, s)

    def text_right(self, x, y, txt, font, size, color, tracking=0.0):
        self._text_at("right", x, y, txt, font, size, color, tracking)

    def text_left(self, x, y, txt, font, size, color, tracking=0.0, raw=False):
        self._text_at("left", x, y, txt, font, size, color, tracking, raw=raw)

    def text_center(self, x, y, txt, font, size, color, raw=False):
        self._text_at("center", x, y, txt, font, size, color, 0.0, raw=raw)

    def line(self, x1, y1, x2, y2, color, width):
        if not self.draw_on:
            return
        self.c.setStrokeColor(color)
        self.c.setLineWidth(width)
        self.c.line(x1, y1, x2, y2)

    def rect(self, x, y, w, h, fill=None, stroke=None, lw=0.5, r=0):
        if not self.draw_on:
            return
        if fill is not None:
            self.c.setFillColor(fill)
        if stroke is not None:
            self.c.setStrokeColor(stroke)
            self.c.setLineWidth(lw)
        mode = 0
        if fill is not None and stroke is not None:
            mode = 1
        elif stroke is not None:
            mode = 1
        if r:
            self.c.roundRect(x, y, w, h, r, stroke=int(stroke is not None), fill=int(fill is not None))
        else:
            self.c.rect(x, y, w, h, stroke=int(stroke is not None), fill=int(fill is not None))

    # ---------------- text flow ----------------
    def wrap(self, txt, font, size, width, tracking=0.0):
        words = (txt or "").split()
        if not words:
            return []
        lines, cur = [], []
        for wd in words:
            cand = " ".join(cur + [wd])
            if not cur or self.w(cand, font, size, tracking) <= width:
                cur.append(wd)
            else:
                lines.append(" ".join(cur))
                cur = [wd]
        if cur:
            lines.append(" ".join(cur))
        return lines

    def para(self, txt, font, size, color, width=None, x_right=None,
             justify=False, lead=1.72, gap_after=0.0, tracking=0.0):
        width = width if width is not None else self.width
        xr = x_right if x_right is not None else self.right
        lines = self.wrap(txt, font, size, width, tracking)
        for i, ln in enumerate(lines):
            self.y -= size * lead
            if justify and i < len(lines) - 1 and " " in shape(ln):
                self._justify(ln, xr, width, font, size, color, tracking)
            else:
                self.text_right(xr, self.y, ln, font, size, color, tracking)
        if gap_after:
            self.y -= gap_after
        return self.y

    def _justify(self, ln, xr, width, font, size, color, tracking=0.0):
        if not self.draw_on:
            return
        vis = shape(ln)
        words = [w for w in vis.split(" ") if w]
        if len(words) < 2:
            self.text_right(xr, self.y, ln, font, size, color, tracking)
            return
        widths = [pdfmetrics.stringWidth(w, font, size) + tracking * max(len(w) - 1, 0) for w in words]
        space = pdfmetrics.stringWidth(" ", font, size)
        total = sum(widths) + space * (len(words) - 1)
        extra = (width - total) / (len(words) - 1)
        x = xr - width
        self.c.setFillColor(color)
        self.c.setFont(font, size)
        for wd, ww in zip(words, widths):
            self.c.drawString(x, self.y, wd)
            x += ww + space + extra

    # ---------------- chrome ----------------
    def sidebar(self):
        bar = 2.3 * MM
        x = PAGE_W - bar
        split = PH * 0.54  # accent من الأعلى حتى 46%
        self.c.setFillColor(HexColor(self.data["meta"].get("accent", "#1B3A5C")))
        self.c.rect(x, split, bar, PH - split, stroke=0, fill=1)
        self.c.setFillColor(HexColor(self.data["meta"].get("accent2", "#B4874A")))
        self.c.rect(x, 0, bar, split, stroke=0, fill=1)

    def sec_head(self, num, title, en=None):
        self.y -= 4.5 * MM * self.k
        size = self.fs(11.4)
        num_size = self.fs(7.2)
        self.text_right(self.right, self.y, f"{num:02d}", "SB", num_size, HexColor("#B4874A"), tracking=0.6)
        num_w = self.w(f"{num:02d}", "SB", num_size, 0.6) + 3 * MM
        self.text_right(self.right - num_w, self.y, title, "SB", size, INK)
        if en:
            self.text_left(self.left, self.y + 0.4 * self.k, en.upper(), "M", self.fs(6.7), MUTED, tracking=self.fs(1.6))
        ly = self.y - 1.2 * MM - size * 0.28
        self.line(self.left, ly, self.right, ly, HAIR, 0.35 * MM)
        self.y = ly - 2.4 * MM * self.k

    def chip(self, x, y, txt, size):
        padx = 2.0 * MM
        h = size * 1.45 + 0.9 * MM
        w = self.w(txt, "R", size) + padx * 2
        if self.draw_on:
            self.rect(x, y, w, h, fill=SOFT, stroke=CHIP_BORDER, lw=0.25 * MM, r=0.9 * MM)
            self.text_right(x + w - padx, y + h / 2 - size * 0.34, txt, "R", size, HexColor("#1B3A5C"))
        return w, h


# ----------------------------------------------------------------------------
# بناء السيرة
# ----------------------------------------------------------------------------
def render(data, path, k=1.0, draw=True, prefs_fixed=None):
    d = Doc(path, data, k=k, draw=draw)
    p = data["personal"]
    if draw:
        d.sidebar()

    # ---------------- header ----------------
    eyebrow_size = d.fs(7.3)
    if draw:
        d.text_right(d.right, d.y - eyebrow_size, p.get("eyebrow", "سيرة ذاتية"), "M", eyebrow_size, MUTED,
                     tracking=eyebrow_size * 0.16)
        tag = p.get("status", "")
        if tag:
            ts = d.fs(8.2)
            tw = d.w(tag, "M", ts)
            dot = 1.9 * MM
            x_right = d.left + tw + dot + 2.2 * MM
            d.c.setFillColor(HexColor("#B4874A"))
            d.c.circle(d.left + 0.95 * MM, d.y - eyebrow_size + ts * 0.30, dot / 2, stroke=0, fill=1)
            d.c.setFillColor(HexColor("#F0E3D2"))
            d.c.circle(d.left + 0.95 * MM, d.y - eyebrow_size + ts * 0.30, dot / 1.25, stroke=0, fill=1)
            d.c.setFillColor(HexColor("#B4874A"))
            d.c.circle(d.left + 0.95 * MM, d.y - eyebrow_size + ts * 0.30, dot / 2, stroke=0, fill=1)
            d.text_left(d.left + dot + 2.2 * MM, d.y - eyebrow_size, tag, "M", ts, HexColor("#1B3A5C"))
    d.y -= eyebrow_size * 1.9

    name_size = d.fs(25)
    d.y -= name_size * 1.06
    if draw:
        d.text_right(d.right, d.y, p["fullName"], "B", name_size, INK)

    role_size = d.fs(10.1)
    d.y -= role_size * 1.55 + 2.2 * MM
    if draw:
        line2 = p.get("jobTitleLine2", "")
        d.text_right(d.right, d.y, p["jobTitle"], "M", role_size, HexColor("#1B3A5C"))
        if line2:
            w1 = d.w(p["jobTitle"], "M", role_size)
            dot = "·"
            dot_w = d.w(dot, "R", role_size)
            d.text_right(d.right - w1 - 1.4 * MM, d.y, dot, "R", role_size, HexColor("#B4874A"))
            d.text_right(d.right - w1 - dot_w - 2.8 * MM, d.y, line2, "M", role_size,
                         HexColor("#1B3A5C"))

    # meta row — يقيس العرض (مع النقاط) ويصغّر تدريجيًا ثم يُسقط المدينة عند الضرورة
    items = [
        (p.get("phone", ""), "tel:" + "".join(ch for ch in p.get("phone", "") if ch.isdigit() or ch == "+")),
        (p.get("email", ""), "mailto:" + p.get("email", "")),
        (p.get("city", ""), None),
        (p.get("linkedin", ""), p.get("linkedinUrl")),
        (p.get("website", ""), p.get("websiteUrl")),
    ]
    items = [(t, u) for t, u in items if t]
    meta_size = d.fs(8.1)
    gap = 4.2 * MM

    def row_width(size, its, gp):
        return sum(d.w(t, "R", size) for t, _ in its) + (len(its) - 1) * (gp + d.w("·", "R", size))

    # 1) تصغير تناسبي حتى يتّسع السطر تمامًا  2) ثم إسقاط المدينة عند اللزوم
    for _ in range(4):
        need = row_width(meta_size, items, gap)
        if need <= d.width:
            break
        meta_size *= max(0.88, (d.width / need) * 0.995)
    if row_width(meta_size, items, gap) > d.width and len(items) > 3:
        items.pop(2)
        gap = 4.4 * MM
    meta_size = max(meta_size, d.fs(6.5))

    d.y -= meta_size * 2.2
    if draw and items:
        x = d.right
        for i, (txt, url) in enumerate(items):
            wd = d.w(txt, "R", meta_size)
            d.text_right(x, d.y, txt, "R", meta_size, BODY)
            if url:
                try:
                    d.c.linkURL(url, (x - wd, d.y - 1.2 * MM, x, d.y + 2.4 * MM), relative=0)
                except Exception:
                    pass
            x -= wd
            if i < len(items) - 1:
                x -= gap / 2
                d.text_center(x, d.y, "·", "R", meta_size, HexColor("#B4874A"))
                x -= gap / 2 + d.w("·", "R", meta_size)
    d.y -= 3.4 * MM
    if draw:
        d.line(d.left, d.y, d.right, d.y, HAIR_STRONG, 0.45 * MM)

    # ---------------- 01 profile ----------------
    d.sec_head(1, "الملخص المهني", "Profile")
    d.para(data["summary"], "R", d.fs(9.25), BODY, justify=True, lead=1.64)

    # ---------------- 02 experience ----------------
    d.sec_head(2, "الخبرات العملية", "Experience")
    for idx, job in enumerate(data["experience"]):
        if idx:
            d.y -= 3.0 * MM * k
            if draw:
                x = d.right
                while x > d.left:
                    d.line(x, d.y + 1.6 * MM, max(x - 1.2 * MM, d.left), d.y + 1.6 * MM, HAIR, 0.3 * MM)
                    x -= 2.4 * MM
            d.y -= 2.4 * MM * k
        role_size = d.fs(10.2)
        d.y -= role_size * 1.35
        if draw:
            d.text_right(d.right, d.y, job["role"], "SB", role_size, INK)
            _s, _e = job.get("start", ""), job.get("end", "")
            dates = f"{_s} إلى {_e}" if (_s and _e) else (_s or _e)
            d.text_left(d.left, d.y, dates, "R", d.fs(8), MUTED)
        org_size = d.fs(8.7)
        d.y -= org_size * 1.85
        if draw:
            org = job["org"]
            place = job.get("place", "")
            if place:
                wpl = d.w(place, "R", org_size)
                d.text_right(d.right, d.y, place, "R", org_size, MUTED)
                d.text_right(d.right - wpl - 1.2 * MM, d.y, "·", "R", org_size, HexColor("#B4874A"))
                d.text_right(d.right - wpl - 2.6 * MM, d.y, org, "M", org_size, HexColor("#1B3A5C"))
            else:
                d.text_right(d.right, d.y, org, "M", org_size, HexColor("#1B3A5C"))
        d.y -= 1.8 * MM * k
        bsize = d.fs(8.9)
        indent = 4.6 * MM
        for b in job["bullets"]:
            lines = d.wrap(b, "R", bsize, d.width - indent)
            for j, ln in enumerate(lines):
                d.y -= bsize * 1.52
                if draw:
                    if j == 0:
                        sq = 1.35 * MM
                        d.c.setFillColor(HexColor("#1B3A5C"))
                        d.c.setFillAlpha(0.78)
                        d.c.rect(d.right - 1.05 * MM - sq, d.y + bsize * 0.28, sq, sq, stroke=0, fill=1)
                        d.c.setFillAlpha(1)
                    d.text_right(d.right - indent, d.y, ln, "R", bsize, BODY)
            d.y -= 0.95 * MM * k

    # ---------------- 03 skills ----------------
    d.sec_head(3, "المهارات", "Skills")
    lab_w = 35 * MM
    gap = 5 * MM
    for grp in data["skills"]:
        items_w = d.width - lab_w - gap
        size = d.fs(8.85)
        vis_items = [it for it in grp["items"]]
        # توزيع العناصر على أسطر مع فاصل ذهبي
        lines, cur = [], []
        for it in vis_items:
            cand = cur + [it]
            wc = sum(d.w(x, "R", size) for x in cand) + 2.4 * MM * (len(cand) - 1)
            if not cur or wc <= items_w:
                cur = cand
            else:
                lines.append(cur)
                cur = [it]
        if cur:
            lines.append(cur)
        lab_size = d.fs(8.55)
        first_y = d.y - lab_size * 1.6
        if draw:
            d.text_right(d.right, first_y, grp["label"], "SB", lab_size, INK)
        for j, ln in enumerate(lines):
            d.y -= size * 1.6
            if draw:
                x = d.right - lab_w - gap
                for m, it in enumerate(ln):
                    wd = d.w(it, "R", size)
                    d.text_right(x, d.y, it, "R", size, BODY)
                    x -= wd
                    if m < len(ln) - 1:
                        x -= 1.2 * MM
                        d.text_center(x, d.y, "·", "R", size, HexColor("#B4874A"))
                        x -= 1.2 * MM
        d.y -= 1.4 * MM * k

    # ---------------- 04 education / languages / certs ----------------
    d.sec_head(4, "التعليم واللغات والدورات", "Education & more")
    col_gap = 6 * MM
    avail = d.width - 2 * col_gap
    fr = (1.08, 0.84, 1.08)
    c1 = avail * fr[0] / sum(fr)
    c2 = avail * fr[1] / sum(fr)
    c3 = avail * fr[2] / sum(fr)
    x1 = d.right              # المؤهل (يمين)
    x2 = x1 - c1 - col_gap
    x3 = x2 - c2 - col_gap
    top_y = d.y
    head_size = d.fs(7.7)
    d.y -= head_size * 1.9
    if draw:
        for x, wcol, t in ((x1, c1, "المؤهل العلمي"), (x2, c2, "اللغات"), (x3, c3, "الدورات والشهادات")):
            d.text_right(x, d.y, t, "SB", head_size, MUTED, tracking=head_size * 0.1)
            d.line(x, d.y - 1.3 * MM, x - wcol, d.y - 1.3 * MM, HAIR, 0.3 * MM)
    d.y -= 1.6 * MM + head_size * 1.5

    kv = d.fs(8.7)
    sub = d.fs(7.95)
    # تعليم
    yy = d.y
    for edu in data["education"]:
        if draw:
            d.text_right(x1, yy, edu["degree"], "SB", kv, INK)
        yy -= sub * 1.55
        for extra in (edu.get("school"), edu.get("year")):
            if extra:
                if draw:
                    d.text_right(x1, yy, extra, "R", sub, MUTED)
                yy -= sub * 1.5
        if edu.get("note"):
            for ln in d.wrap(edu["note"], "R", d.fs(7.9), c1):
                if draw:
                    d.text_right(x1, yy, ln, "R", d.fs(7.9), MUTED)
                yy -= sub * 1.5
    # لغات
    yy2 = d.y
    for lg in data["languages"]:
        if draw:
            d.text_right(x2, yy2, lg["name"], "SB", kv, INK)
        yy2 -= sub * 1.5
        for ln in d.wrap(lg["level"], "R", sub, c2):
            if draw:
                d.text_right(x2, yy2, ln, "R", sub, MUTED)
            yy2 -= sub * 1.5
        yy2 -= 0.8 * MM
    # شهادات
    chip_size = d.fs(7.6)
    chip_h = chip_size * 1.45 + 0.9 * MM
    cx = x3
    cy = d.y + chip_size * 0.55          # أعلى السطر الحالي
    row_h = chip_h
    for cert in data["certifications"]:
        wch = d.w(cert, "R", chip_size) + 4.0 * MM
        if cx - wch < x3 - c3 - 0.1:      # لا يتّسع → سطر جديد
            cx = x3
            cy -= (row_h + 1.1 * MM)
            row_h = chip_h
        if draw:
            d.chip(cx - wch, cy - chip_h, cert, chip_size)
        cx -= (wch + 1.3 * MM)
    cert_bottom = cy - row_h
    d.y = min(yy, yy2, cert_bottom) - 1.0 * MM

    # ---------------- 05 availability ----------------
    if data.get("availability"):
        d.sec_head(5, "الجاهزية", "Availability")
        items = data["availability"]
        asize = d.fs(8.05)
        pad = 3.2 * MM
        inner = d.width - pad * 2 - 3 * MM
        # سطر واحد إن أمكن وإلا كل بند في سطر
        lines = []
        cur, curw = [], 0
        for it in items:
            wi = d.w(it, "R", asize)
            need = wi + (5.5 * MM if cur else 0)
            if not cur or curw + need <= inner:
                cur.append(it)
                curw += need
            else:
                lines.append(cur)
                cur, curw = [it], wi
        if cur:
            lines.append(cur)
        box_h = len(lines) * asize * 1.75 + pad * 1.2
        box_y = d.y - box_h
        if draw:
            d.rect(d.left, box_y, d.width, box_h, fill=SOFT)
            d.c.setFillColor(HexColor("#B4874A"))
            d.c.rect(d.right - 0.8 * MM, box_y, 0.8 * MM, box_h, stroke=0, fill=1)
            yy = box_y + box_h - pad * 0.6 - asize
            for ln in lines:
                x = d.right - pad
                for it in ln:
                    wi = d.w(it, "R", asize)
                    d.c.setFillColor(HexColor("#8FA3B8"))
                    d.c.circle(x - 0.6 * MM, yy + asize * 0.32, 0.6 * MM, stroke=0, fill=1)
                    d.text_right(x - 2.2 * MM, yy, it, "R", asize, BODY)
                    x -= (wi + 2.2 * MM + 5.5 * MM)
                yy -= asize * 1.75
        d.y = box_y - 1.0 * MM

    # ---------------- footer ----------------
    foot_size = d.fs(7.4)
    foot_y = d.bottom
    if draw:
        d.line(d.left, foot_y + 3.6 * MM, d.right, foot_y + 3.6 * MM, HAIR, 0.3 * MM)
        d.text_right(d.right, foot_y, data.get("footerNote", ""), "R", foot_size, MUTED)
        right_txt = f'{p.get("phone","")}  ·  {p.get("email","")}'
        d.text_left(d.left, foot_y, right_txt, "M", foot_size, HexColor("#1B3A5C"))

    fits = d.y > foot_y + 5.0 * MM
    if draw:
        d.c.showPage()
        d.c.save()
    return fits, d.y


def main(argv):
    data_path = os.path.join(HERE, "بيانات", "عام-النخبة.json")
    out = None
    for a in argv:
        if a.startswith("--data="):
            data_path = a.split("=", 1)[1]
        elif a.startswith("--out="):
            out = a.split("=", 1)[1]

    data_path = data_path if os.path.isabs(data_path) else os.path.join(ROOT, data_path)
    with open(data_path, encoding="utf-8") as fh:
        data = json.load(fh)

    base = data.get("meta", {}).get("fileBase", "cv-elite")
    out = out or os.path.join(HERE, "سير", f"{base}.pdf")
    if not os.path.isabs(out):
        cand = os.path.join(ROOT, out)
        out = cand if out.startswith("cv/") else os.path.join(HERE, "سير", out)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)

    _prepare_fonts()

    chosen = None
    k = 1.0
    while k >= 0.78:
        fits, _y = render(data, out, k=k, draw=False)
        if fits:
            chosen = (k, True)
            break
        k = round(k - 0.01, 2)
    if chosen is None:
        chosen = (0.78, False)

    if not chosen[1]:
        print("⚠️  المحتوى أطول من صفحة واحدة حتى بأصغر مقياس — يُنصح باختصار بندين.", file=sys.stderr)

    fits, y_end = render(data, out, k=chosen[0], draw=True)
    print(f"PDF  → {out}   (مقياس {chosen[0]:.2f} · {'صفحة واحدة ✓' if fits else 'يتجاوز الصفحة ✗'})")
    return 0 if fits else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
