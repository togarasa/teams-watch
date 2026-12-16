"""Builds docs/user-guide.html from docs/user-guide.md (images and videos stay relative).
Run: .venv\\Scripts\\python.exe docs\\tools\\build_guide.py"""
import os

import markdown

DOCS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSS = """
body { font-family: "Segoe UI", sans-serif; max-width: 900px; margin: 32px auto; padding: 0 20px; color: #1d2433; line-height: 1.55; }
h1 { color: #005AFF; border-bottom: 3px solid #005AFF; padding-bottom: 8px; }
h2 { margin-top: 36px; color: #12306b; }
img { max-width: 100%; border-radius: 6px; box-shadow: 0 3px 16px #0002; }
img[alt="Desktop icon"] { width: 72px; box-shadow: none; vertical-align: middle; }
video { max-width: 100%; border-radius: 6px; background: #000; display: block; }
table { border-collapse: collapse; width: 100%; margin: 12px 0; }
th, td { border: 1px solid #d5dbe6; padding: 7px 10px; text-align: left; vertical-align: top; }
th { background: #eef3ff; }
blockquote { border-left: 4px solid #ffb400; background: #fff8e6; margin: 12px 0; padding: 8px 14px; }
code { background: #f1f3f7; padding: 1px 5px; border-radius: 4px; }
hr { border: 0; border-top: 1px solid #e3e7ef; margin: 32px 0; }
"""


def build():
    with open(os.path.join(DOCS, "user-guide.md"), encoding="utf-8") as f:
        body = markdown.markdown(f.read(), extensions=["tables", "toc"])
    html = (f"<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
            f"<title>Teams watcher - user guide</title><style>{CSS}</style></head><body>\n{body}\n</body></html>\n")
    target = os.path.join(DOCS, "user-guide.html")
    with open(target, "w", encoding="utf-8") as f:
        f.write(html)
    print("written", target)


if __name__ == "__main__":
    build()
