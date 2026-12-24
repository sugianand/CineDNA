#!/usr/bin/env python3
"""Regenerate every Chrome Web Store image in this folder.

    python3 extension/store/build.py                 # render the extension next to this folder
    python3 extension/store/build.py --extension DIR # render another copy of the extension

The popup, side panel and "Movies like this" button are the shipped files, run in
Chromium with chrome.* stubbed and the CineDNA API answered from fixtures.json.
Posters and fonts are downloaded at build time (nothing is added to the extension).
Needs: pip install playwright pillow && playwright install chromium
"""
import argparse
import base64
import hashlib
import html
import io
import json
import re
import tempfile
import urllib.request
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
ORIGIN = 'http://cinedna.test'
FIXTURES = json.loads((HERE / 'fixtures.json').read_text(encoding='utf-8'))
DETAILS = json.loads((HERE / 'fixtures-details.json').read_text(encoding='utf-8'))
CACHE = Path(tempfile.gettempdir()) / 'cinedna-store-cache'
TAGLINE = 'Find movies by how they feel'

CHROME_STUB = """
const area = () => { const data = {}; return {
  get: async (k) => (k in data ? { [k]: data[k] } : {}),
  set: async (o) => Object.assign(data, o),
  remove: async (k) => { delete data[k] } } };
window.chrome = {
  storage: { sync: area(), session: area(), onChanged: { addListener() {} } },
  windows: { getCurrent: async () => ({ id: 1 }) },
  sidePanel: { open: async () => {} },
  runtime: { openOptionsPage() {}, sendMessage: async () => ({ ok: true }) },
};
"""


def fetch(url):
    CACHE.mkdir(exist_ok=True)
    path = CACHE / hashlib.sha256(url.encode()).hexdigest()
    if not path.exists():
        with urllib.request.urlopen(url, timeout=60) as response:
            path.write_bytes(response.read())
    return path.read_bytes()


def data_uri(data, mime):
    return f'data:{mime};base64,{base64.b64encode(data).decode()}'


def font_css():
    css = fetch('https://fonts.googleapis.com/css2?family=Big+Shoulders+Display:wght@800;900'
                '&family=Instrument+Sans:wght@400;500;600;700&display=swap').decode()
    return re.sub(r'url\((https://[^)]+)\)', lambda m: f'url({data_uri(fetch(m[1]), "font/ttf")})', css)


def poster(title, size='w342'):
    for results in FIXTURES.values():
        for result in results:
            if result['movie']['title'] == title:
                url = result['movie']['poster_url'].replace('/w500/', f'/{size}/')
                return data_uri(fetch(url), 'image/jpeg')
    raise KeyError(title)


# ---------------------------------------------------------------- real extension UI

def serve(extension):
    def handle(route):
        url = route.request.url
        if url.startswith(ORIGIN):
            path = extension / url[len(ORIGIN) + 1:].split('?')[0]
            mime = {'.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css',
                    '.png': 'image/png', '.svg': 'image/svg+xml'}.get(path.suffix, 'text/plain')
            route.fulfill(body=path.read_bytes(), content_type=mime)
        elif '/api/search' in url:
            cors = {'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Headers': '*'}
            if route.request.method == 'OPTIONS':
                route.fulfill(status=204, headers=cors)
                return
            results = FIXTURES[route.request.post_data_json['query']]
            route.fulfill(json={'results': results}, headers=cors)
        elif '/api/providers' in url or '/api/details' in url:
            # One movie's details (Paddington 2), the only result the images expand.
            key = 'providers' if '/api/providers' in url else 'details'
            route.fulfill(json=DETAILS[key], headers={'Access-Control-Allow-Origin': '*'})
        elif '/api/trending' in url:
            route.fulfill(json=[], headers={'Access-Control-Allow-Origin': '*'})
        elif url.startswith('https://image.tmdb.org/'):
            route.fulfill(body=fetch(url), content_type='image/jpeg')
        else:
            route.abort()
    return handle


def capture_ui(browser, extension, page_name, query, width, height, expand=None):
    """Screenshot popup.html or sidepanel.html after a real search, at 2x."""
    context = browser.new_context(viewport={'width': width, 'height': height}, device_scale_factor=2,
                                  reduced_motion='reduce')
    context.add_init_script(CHROME_STUB)
    context.route('**/*', serve(extension))
    page = context.new_page()
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(f'{ORIGIN}/{page_name}')
    page.fill('#query', query)
    page.press('#query', 'Enter')
    page.wait_for_selector('#results .result')
    if expand:
        item = page.locator('.result-item', has_text=expand).first
        item.locator('.result-toggle').click()
        page.wait_for_selector('.result-item.open .panel-details .facts')
        page.wait_for_selector('.result-item.open .providers')
        # Bring the opened result to the top of the view.
        item.evaluate("(node) => window.scrollTo(0, node.getBoundingClientRect().top + window.scrollY - 10)")
    page.evaluate('document.activeElement.blur()')
    page.wait_for_load_state('networkidle')
    assert not errors, errors
    shot = page.screenshot()
    context.close()
    return data_uri(shot, 'image/png')


FILM_PAGE = """<!doctype html><meta charset="utf-8"><style>FONTS
body{margin:0;background:#fff;color:#22252b;font:15px/1.55 'Instrument Sans',sans-serif}
nav{height:44px;background:#eceef1;display:flex;align-items:center;gap:18px;padding:0 28px}
nav i{display:block;height:9px;width:54px;border-radius:5px;background:#c9ced6}
main{display:flex;gap:28px;padding:30px 28px}
img{width:190px;height:285px;border-radius:8px;flex:none}
h1{margin:0;font-size:40px;line-height:1.1}p{margin:10px 0}.meta{color:#6a707b}
</style><nav><i></i><i></i><i></i></nav><main><img src="POSTER" alt="">
<div><h1><span data-testid="hero__primary-text">Amélie</span></h1><p class="meta">2001 · Comedy, Romance</p>
<p>A shy waitress in Paris quietly sets about improving the lives of the people around her, and slowly finds the courage to look after her own.</p></div></main>"""


def capture_film_page(browser, extension, fonts, width, height):
    """An unbranded film page, with the shipped content script adding its real button."""
    url = 'https://www.imdb.com/title/tt0211915/'
    context = browser.new_context(viewport={'width': width, 'height': height}, device_scale_factor=2)
    context.add_init_script(CHROME_STUB)
    body = FILM_PAGE.replace('FONTS', fonts).replace('POSTER', poster('Amélie'))
    context.route('**/*', lambda r: r.fulfill(body=body, content_type='text/html')
                  if r.request.url == url else r.abort())
    page = context.new_page()
    page.goto(url)
    page.add_style_tag(path=str(extension / 'content/content.css'))
    page.add_script_tag(path=str(extension / 'content/imdb.js'))
    page.wait_for_selector('.cinedna-button')
    page.evaluate('document.fonts.ready')
    shot = page.screenshot()
    context.close()
    return data_uri(shot, 'image/png')


# ---------------------------------------------------------------- compositions

BASE_CSS = """
*{box-sizing:border-box;margin:0;padding:0}
body{position:relative;overflow:hidden;color:#eeeaf7;font-family:'Instrument Sans',sans-serif;
  background:radial-gradient(760px 420px at 0 0,rgba(122,36,67,.75),transparent 70%),
    radial-gradient(700px 500px at 100% 100%,rgba(255,200,92,.10),transparent 70%),#150f26}
h1,.name{font-family:'Big Shoulders Display';font-weight:900;text-transform:uppercase;color:#ffc85c;line-height:.92;
  text-shadow:0 0 28px rgba(255,200,92,.35)}
.rail{height:12px;background:radial-gradient(circle,#ffe3a6 0 3px,rgba(255,200,92,.35) 4.5px,transparent 6px) 0 0/24px 12px repeat-x}
.abs{position:absolute}
.shot{display:block;box-shadow:0 30px 80px rgba(0,0,0,.6);border:1px solid rgba(238,234,247,.18);border-radius:14px}
.side{left:72px;top:0;height:800px;display:flex;flex-direction:column;justify-content:center;gap:28px}
.side h1{font-size:112px}
.side p{font-size:28px;line-height:1.4;color:#cfc9e2}
.side .rail{width:240px}
.top{left:0;top:0;width:1280px;height:128px;display:flex;align-items:center;justify-content:center}
.top h1{font-size:70px}
/* Generic browser window: no real product's chrome. */
.win{left:40px;top:128px;width:1200px;height:692px;border-radius:16px;overflow:hidden;background:#fff;
  box-shadow:0 30px 80px rgba(0,0,0,.6)}
.tools{height:50px;background:#dfe1e7;display:flex;align-items:center;gap:10px;padding:0 18px}
.dot{width:12px;height:12px;border-radius:50%;background:#aab0bc}
.url{margin-left:18px;width:520px;height:30px;border-radius:15px;background:#fff;color:#6a707b;font-size:14px;line-height:30px;padding:0 16px}
.ext{margin-left:auto;width:28px;height:28px}
.view{display:flex;height:642px}
.page{position:relative;width:782px;height:622px;color:#2b2e35;background:#fff;overflow:hidden}
.panel{width:418px;height:622px;border-left:1px solid #c9ced6;background:#1b1530}
.panel img{display:block;width:417px;height:622px}
article{padding:40px 64px}
article .kicker{height:10px;width:110px;background:#c9ced6;border-radius:5px;margin-bottom:20px}
article h2{font-size:38px;line-height:1.15;margin-bottom:22px}
article p{font-size:21px;line-height:1.65;margin-bottom:20px}
article .lines i{display:block;height:11px;border-radius:6px;background:#e3e5ea;margin-bottom:17px}
mark{background:#b9d3ff;color:inherit}
.menu{left:250px;top:290px;width:490px;background:#fff;border:1px solid #cfd3da;border-radius:10px;padding:8px 0;
  box-shadow:0 18px 50px rgba(20,20,40,.3);font-size:17px}
.menu div{display:flex;align-items:center;gap:12px;height:40px;padding:0 16px;color:#3b3f47}
.menu .on{background:#1b1530;color:#ffe4ae;font-weight:600}
.menu img{width:20px;height:20px}
.menu .gap{width:20px}
.menu hr{border:0;border-top:1px solid #e3e5ea;margin:6px 0}
.note{left:64px;bottom:22px;font-size:13px;color:#8a909b}
/* Marquee of posters */
.sign{border:3px solid #342a55;border-radius:22px;background:#0f0a1d;box-shadow:0 24px 60px rgba(0,0,0,.5)}
.bulb{position:absolute;border-radius:50%;background:#ffe3a6;box-shadow:0 0 10px 2px rgba(255,200,92,.65)}
.posters{display:flex;justify-content:center;align-items:center}
.posters img{display:block;border-radius:8px;object-fit:cover}
"""


def side(title, sub):
    return f'<div class="abs side" style="width:620px"><h1>{title}</h1><div class="rail"></div><p>{sub}</p></div>'


def window(title, url, page, panel, icon):
    return (f'<div class="abs top"><h1>{title}</h1></div><div class="abs win"><div class="tools">'
            f'<span class="dot"></span><span class="dot"></span><span class="dot"></span><span class="url">{url}</span>'
            f'<img class="ext" src="{icon}" alt=""></div><div class="view"><div class="page">{page}</div>'
            f'<div class="panel"><img src="{panel}" alt=""></div></div></div>')


def article(heading, paragraphs):
    body = ''.join(f'<p>{p}</p>' for p in paragraphs)
    lines = ''.join(f'<i style="width:{w}%"></i>' for w in (96, 100, 91, 97, 58))
    return f'<article><div class="kicker"></div><h2>{heading}</h2>{body}<div class="lines">{lines}</div></article>'


def sign(left, top, width, height, posters, poster_width, gap, bulb, step):
    """A lit marquee frame holding a row of posters."""
    inset = bulb * 1.6
    spots = []
    across, down = round((width - 2 * inset) / step), round((height - 2 * inset) / step)
    for i in range(across + 1):
        x = inset + i * (width - 2 * inset) / across
        spots += [(x, inset), (x, height - inset)]
    for i in range(1, down):
        y = inset + i * (height - 2 * inset) / down
        spots += [(inset, y), (width - inset, y)]
    bulbs = ''.join(f'<i class="bulb" style="left:{x - 3 - bulb / 2:.1f}px;top:{y - 3 - bulb / 2:.1f}px;'
                    f'width:{bulb}px;height:{bulb}px"></i>' for x, y in spots)
    images = ''.join(f'<img src="{poster(t)}" alt="" style="width:{poster_width}px;height:{poster_width * 1.5}px">'
                     for t in posters)
    return (f'<div class="abs sign posters" style="left:{left}px;top:{top}px;width:{width}px;height:{height}px;gap:{gap}px">'
            f'{bulbs}{images}</div>')


def render(browser, fonts, body, width, height, out):
    page = browser.new_page(viewport={'width': width, 'height': height})
    page.set_content(f'<!doctype html><meta charset="utf-8"><style>{fonts}{BASE_CSS}'
                     f'body{{width:{width}px;height:{height}px}}</style>{body}')
    page.evaluate('Promise.all([...document.fonts].map((f) => f.load())).then(() => document.fonts.ready)')
    page.wait_for_load_state('networkidle')
    image = Image.open(io.BytesIO(page.screenshot())).convert('RGB')
    page.close()
    assert image.size == (width, height), image.size
    out.parent.mkdir(exist_ok=True)
    image.save(out)
    print(f'{out.relative_to(HERE)}  {width}x{height}')


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--extension', type=Path, default=HERE.parent, help='extension folder to render')
    extension = parser.parse_args().extension.resolve()
    fonts = font_css()
    icon = data_uri((extension / 'icons/icon128.png').read_bytes(), 'image/png')
    shots = HERE / 'screenshots'

    with sync_playwright() as p:
        browser = p.chromium.launch()

        def panel(query):  # displayed at 1.1x inside the browser mock
            return capture_ui(browser, extension, 'sidepanel.html', query, 380, 566)

        popup = capture_ui(browser, extension, 'popup.html', 'cozy rainy day movie', 380, 580)
        render(browser, fonts,
               side('Describe<br>a vibe.<br>Get movies.', 'Picks with a match score<br>and the reason why.')
               + f'<img class="abs shot" src="{popup}" alt="" style="left:728px;top:41px;width:471px;height:718px">',
               1280, 800, shots / '1-describe-a-vibe.png')

        cafe = article('A slow Sunday, and nowhere to be', [
            'Rain on the window, a pot of something warm, and the long, quiet afternoon still ahead of you.',
            'Some days call for a film that is gentle more than it is clever. The trick is finding one that '
            'matches the mood rather than the genre.'])
        render(browser, fonts,
               window('Open beside what you’re reading', 'example.com/a-slow-sunday', cafe,
                      panel('cozy rainy day movie'), icon),
               1280, 800, shots / '2-side-panel.png')

        family = article('What we watched this winter', [
            'The clear favourite in our house was <mark>Paddington 2</mark>, which managed to keep a '
            'six-year-old and two tired adults equally happy.'])
        menu = (f'<div class="abs menu"><div><span class="gap"></span>Copy</div>'
                f'<div><span class="gap"></span>Search the web for “Paddington 2”</div><hr>'
                f'<div class="on"><img src="{icon}" alt="">Find movies like “Paddington 2” on CineDNA</div></div>')
        render(browser, fonts,
               window('Right-click any title', 'example.com/winter-watching', family + menu,
                      panel('movies like Paddington 2'), icon),
               1280, 800, shots / '3-right-click.png')

        film = capture_film_page(browser, extension, fonts, 626, 498)  # displayed at 1.25x
        film_page = (f'<img src="{film}" alt="" style="display:block;width:782px;height:622px">'
                     '<div class="abs note">Illustrative film page. CineDNA is not affiliated with IMDb or Letterboxd.</div>')
        render(browser, fonts,
               window('“Movies like this” on IMDb &amp; Letterboxd', 'A movie page', film_page,
                      panel('movies like Amélie (2001)'), icon),
               1280, 800, shots / '4-movies-like-this.png')

        # Needs extension 1.1.0 or newer (expandable results).
        opened = capture_ui(browser, extension, 'sidepanel.html', 'cozy rainy day movie', 420, 640,
                            expand='Paddington 2')
        render(browser, fonts,
               side('Where to<br>stream it.', 'Open any pick for services,<br>cast and the trailer.<br>'
                    '<small style="font-size:18px;color:#a49dbd">US streaming data. Availability changes.</small>')
               + f'<img class="abs shot" src="{opened}" alt="" style="left:708px;top:28px;width:488px;height:744px">',
               1280, 800, shots / '5-where-to-stream.png')

        logo = data_uri((extension.parent / 'frontend/public/favicon.svg').read_bytes(), 'image/svg+xml')
        titles = ['Paddington 2', 'Amélie', 'My Neighbor Totoro', 'The Princess Bride', 'Interstellar']

        def brand(x, y, mark, size):
            return (f'<div class="abs" style="left:{x}px;top:{y}px;display:flex;align-items:center;gap:{mark // 4}px">'
                    f'<img src="{logo}" alt="" width="{mark}" height="{mark}">'
                    f'<span class="name" style="font-size:{size}px">CineDNA</span></div>')

        render(browser, fonts,
               '<div style="position:absolute;inset:0;display:flex;flex-direction:column;align-items:center">'
               f'<div style="position:relative;width:440px;height:96px"><div style="position:absolute;inset:0;'
               f'display:flex;justify-content:center;align-items:flex-end;gap:14px"><img src="{logo}" alt="" width="64" height="64">'
               '<span class="name" style="font-size:76px;line-height:.86">CineDNA</span></div></div>'
               f'<p style="margin-top:12px;font-size:23px;font-weight:600">{TAGLINE}</p></div>'
               + sign(22, 148, 396, 118, titles, 60, 10, 6, 22),
               440, 280, HERE / 'promo-small-440x280.png')

        render(browser, fonts,
               brand(72, 112, 96, 112)
               + '<p class="abs" style="left:72px;top:262px;width:470px;font-family:\'Big Shoulders Display\';'
                 f'font-weight:800;font-size:72px;line-height:1;text-transform:uppercase">{TAGLINE}</p>'
               + '<div class="abs rail" style="left:72px;top:454px;width:240px"></div>'
               + sign(600, 116, 744, 328, titles, 122, 14, 10, 36),
               1400, 560, HERE / 'marquee-1400x560.png')
        browser.close()


if __name__ == '__main__':
    main()
