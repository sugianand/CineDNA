#!/usr/bin/env python3
"""Regenerate public/og-image.png, the 1200x630 card shown when a link is shared.

    pip install playwright && playwright install chromium
    python frontend/scripts/make-og-image.py

Needs network access for the two Google Fonts the site uses.
"""

import os
from pathlib import Path

from playwright.sync_api import sync_playwright

PUBLIC = Path(__file__).resolve().parents[1] / "public"

PAGE = """<!doctype html>
<meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=Big+Shoulders+Display:wght@600;900&family=Instrument+Sans:wght@500&display=block" rel="stylesheet">
<style>
  * { margin: 0; padding: 0; box-sizing: border-box; }
  body {
    width: 1200px; height: 630px; overflow: hidden; color: #eeeaf7;
    background:
      radial-gradient(760px 420px at 12% -5%, rgba(122, 36, 67, 0.75), transparent 72%),
      radial-gradient(700px 420px at 100% 105%, rgba(122, 36, 67, 0.45), transparent 70%),
      #1b1530;
  }
  /* The marquee: a frame with a bulb every 48px along each side. */
  .frame { position: absolute; inset: 42px; border: 2px solid #342a55; border-radius: 6px; }
  i {
    position: absolute; width: 16px; height: 16px; margin: -8px; border-radius: 50%;
    background: radial-gradient(circle, #fff3d4 0 3px, #ffc85c 6px, #e8a93a 8px);
    box-shadow: 0 0 14px 4px rgba(255, 200, 92, 0.45);
  }
  main { position: absolute; inset: 0; display: grid; place-content: center; justify-items: center; }
  .lockup { display: flex; align-items: center; gap: 40px; }
  .lockup svg { width: 164px; height: 164px; border-radius: 41px; box-shadow: 0 0 60px rgba(255, 200, 92, 0.38); }
  h1 { font: 900 232px/0.82 "Big Shoulders Display"; text-transform: uppercase; padding-top: 16px; }
  .tagline { margin-top: 48px; font: 600 58px/1 "Big Shoulders Display"; text-transform: uppercase; letter-spacing: 0.04em; color: #ffc85c; }
  .sub { margin-top: 20px; font: 500 27px/1.3 "Instrument Sans"; color: #a49dbd; }
</style>
<div class="frame"></div>
<main>
  <div class="lockup">__LOGO__<h1>CineDNA</h1></div>
  <p class="tagline">Find movies by how they feel</p>
  <p class="sub">Describe a mood. Get films that match it.</p>
</main>
<script>
  const bulb = (x, y) => {
    const b = document.body.appendChild(document.createElement('i'));
    b.style.left = x + 'px';
    b.style.top = y + 'px';
  };
  for (let x = 43; x <= 1157; x += 1114 / 23) { bulb(x, 43); bulb(x, 587); }
  for (let y = 43 + 544 / 11; y < 580; y += 544 / 11) { bulb(43, y); bulb(1157, y); }
</script>
"""


def main():
    logo = (PUBLIC / "favicon.svg").read_text(encoding="utf-8")
    target = PUBLIC / "og-image.png"
    proxy = os.getenv("HTTPS_PROXY")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(proxy={"server": proxy} if proxy else None)
        page = browser.new_page(viewport={"width": 1200, "height": 630}, device_scale_factor=1)
        page.set_content(PAGE.replace("__LOGO__", logo), wait_until="load")
        # A fallback face would ship unnoticed, so insist on the real ones.
        loaded = page.evaluate("""async () => {
            await document.fonts.ready;
            const wanted = ['900 232px "Big Shoulders Display"', '600 58px "Big Shoulders Display"', '500 27px "Instrument Sans"'];
            const faces = await Promise.all(wanted.map((font) => document.fonts.load(font)));
            return faces.every((list) => list.length > 0);
        }""")
        if not loaded:
            raise SystemExit("Google Fonts did not load; not writing the image.")
        page.screenshot(path=str(target))
        browser.close()
    print(f"Wrote {target} ({target.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
