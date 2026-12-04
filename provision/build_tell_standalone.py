"""Inline tell.html + its scripts into one offline file: dist/Lam-Tell-Stories.html"""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "webresources", "lam_", "html")
OUT = os.path.join(ROOT, "dist", "Lam-Tell-Stories.html")


def inline(m):
    with open(os.path.join(SRC, m.group(1)), encoding="utf-8") as fh:
        return "<script>\n" + fh.read().replace("</script", "<\\/script") + "\n</script>"


with open(os.path.join(SRC, "tell.html"), encoding="utf-8") as fh:
    html = re.sub(r'<script src="([^"]+)"></script>', inline, fh.read())
os.makedirs(os.path.dirname(OUT), exist_ok=True)
with open(OUT, "w", encoding="utf-8") as fh:
    fh.write(html)
print(OUT, len(html), "bytes")
