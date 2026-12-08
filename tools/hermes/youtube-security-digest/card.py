#!/usr/bin/env python3
"""Local text card (1080x1350 PNG, IG 4:5). No network, no paid API.
Usage: card.py OUT.png "HEADLINE" "sub line" ["footer"]"""
import sys
from PIL import Image, ImageDraw, ImageFont
W, H = 1080, 1350
def font(sz, bold=True):
    return ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", sz, index=1 if bold else 0)
def wrap(d, t, f, maxw):
    lines, cur = [], ""
    for w in t.split():
        if d.textlength((cur + " " + w).strip(), font=f) <= maxw: cur = (cur + " " + w).strip()
        else: lines.append(cur); cur = w
    return lines + [cur]
def make(out, head, sub, foot="Trendi | Small business security"):
    im = Image.new("RGB", (W, H), "#0f172a"); d = ImageDraw.Draw(im)
    d.rectangle([80, 120, 200, 132], fill="#f59e0b")
    y = 200
    for l in wrap(d, head, font(104), W - 160): d.text((80, y), l, font=font(104), fill="white"); y += 124
    y += 50
    for l in wrap(d, sub, font(46, False), W - 160): d.text((80, y), l, font=font(46, False), fill="#cbd5e1"); y += 64
    d.text((80, H - 130), foot, font=font(36), fill="#f59e0b")
    im.save(out)
if __name__ == "__main__":
    make(sys.argv[1], sys.argv[2], sys.argv[3], *(sys.argv[4:5]))
