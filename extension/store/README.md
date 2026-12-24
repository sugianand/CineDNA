# Chrome Web Store listing kit

- `listing.md`: all the text for the dashboard, and which image goes in which field.
- `screenshots/`: five 1280×800 screenshots.
- `promo-small-440x280.png`, `marquee-1400x560.png`: promo tiles.
- `build.py`, `fixtures.json`, `fixtures-details.json`: regenerate the images.

Nothing here ships in the extension zip (`package.sh` copies only the files it lists).

## Regenerate

Needs extension 1.1.0 or newer.

```bash
pip install playwright pillow
playwright install chromium
python3 extension/store/build.py
```

Run it again whenever the popup, side panel or "Movies like this" button changes. It runs the real extension files with `chrome.*` stubbed and the CineDNA API answered from the fixtures, so it needs network access only for posters (`image.tmdb.org`) and Google Fonts. `--extension DIR` renders another checkout.

The fixtures hold what the images show, mostly captured from the live CineDNA API. Two edits were made by hand: the "You've Got Mail" score and reason, and service logos were removed so the streaming chips show names only. The browser window, articles and film page are invented mock-ups.

The extension's own text uses whatever fonts the build machine has, as it does for users, so screenshots differ slightly between operating systems. Look at every image after rebuilding.

## Upload

1. Run `extension/package.sh` and upload `extension/dist/cinedna-extension.zip` at the [developer dashboard](https://chrome.google.com/webstore/devconsole).
2. **Store listing** tab: description, category, language and graphics from `listing.md`.
3. **Privacy practices** tab: single purpose, justifications, data usage and privacy policy URL from `listing.md`.

The privacy policy and support links point at `main` on GitHub, so check that they open (while signed out) before submitting.
