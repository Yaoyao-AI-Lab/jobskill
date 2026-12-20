#!/usr/bin/env python3
"""Print an explicitly approved local HTML resume; basic checks, not visual QA."""
import argparse
from pathlib import Path
import tempfile
import hashlib
import re


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('html', type=Path)
    p.add_argument('pdf', type=Path)
    p.add_argument('--approved', action='store_true', help='Only after explicit user approval of this HTML')
    p.add_argument('--chromium', help='Optional installed Chromium executable')
    p.add_argument('--sha256', help='Digest recorded when this version was presented for review')
    p.add_argument('--engine', choices=['chromium','story'], default='chromium')
    a = p.parse_args()
    if not a.approved:
        p.error('User approval of the current HTML is required (--approved).')
    src, dst = a.html.resolve(), a.pdf.resolve()
    if not src.is_file() or src.suffix.lower() != '.html' or dst.suffix.lower() != '.pdf':
        p.error('Expected an existing local .html input and .pdf output.')
    if dst.exists():
        p.error('Output already exists; use a new version filename.')
    raw = src.read_bytes()
    if not a.sha256 or hashlib.sha256(raw).hexdigest() != a.sha256.lower():
        p.error('Review digest missing or changed. Return to HTML review.')
    markup = raw.decode('utf-8')
    if re.search(r'<(?:script|img|object|iframe|link|embed|base|svg|video|audio)\b|@import|url\s*\(|\son\w+\s*=', markup, re.I):
        p.error('Use only the generated offline text template.')
    if '{{' in markup or '}}' in markup.split('</style>')[-1]:
        p.error('Template fields are incomplete.')
    import fitz
    dst.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dst.parent) as tmp:
        candidate = Path(tmp) / 'candidate.pdf'
        if a.engine == 'story':
            story = fitz.Story(html=markup, user_css='body {margin:0;font-family:sans-serif} main {padding:0}')
            box = fitz.Rect(0,0,595.276,841.89)
            writer = fitz.DocumentWriter(str(candidate))
            try:
                for _ in range(30):
                    device = writer.begin_page(box)
                    more, _ = story.place(box + (40,36,-40,-36))
                    story.draw(device)
                    writer.end_page()
                    if not more:
                        break
                else:
                    raise SystemExit('Overlong or unbreakable content. Review layout.')
            finally:
                writer.close()
        else:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as pw:
                options = {'headless': True}
                if a.chromium:
                    options['executable_path'] = a.chromium
                browser = pw.chromium.launch(**options)
                try:
                    page = browser.new_page(java_script_enabled=False, offline=True)
                    page.route('**/*', lambda route: route.abort())
                    page.set_content(markup, wait_until='load', timeout=15000)
                    page.pdf(path=str(candidate), format='A4', print_background=True,
                             prefer_css_page_size=False, display_header_footer=False)
                finally:
                    browser.close()
        with fitz.open(candidate) as doc:
            if not len(doc):
                raise SystemExit('No pages generated.')
            for i, page in enumerate(doc, 1):
                if abs(page.rect.width-595.28)>2 or abs(page.rect.height-841.89)>2:
                    raise SystemExit(f'Page {i}: not A4.')
                if not page.get_text().strip():
                    raise SystemExit(f'Page {i}: blank or no extractable text.')
            count = len(doc)
        # Exclusive creation avoids accidental overwrite.
        with dst.open('xb') as f:
            f.write(candidate.read_bytes())
    print(f'Created {dst.name}: {count} A4 page(s), extractable text. Visual/content QA still required.')


if __name__ == '__main__':
    main()
