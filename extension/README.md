# CineDNA Chrome extension

Movie recommendations by vibe, from the Chrome toolbar. Manifest V3, plain HTML/CSS/ES modules, no build step.

## What it does

- **Popup** (toolbar icon, or `Alt+Shift+M`): describe a vibe or a movie you loved and get up to 12 picks with a match score and the reason. Clicking a title opens it on CineDNA; clicking anywhere else on a result shows its details (below). The last search is remembered until you close the browser.
- **Side panel**: the same search with more room. Use "Open in side panel" in the popup.
- **Result details**: where to stream, rent or buy it in the United States (from JustWatch via TMDB), runtime, rating, certification, director, top cast, a short overview and a trailer link. The popup shows one at a time; the side panel any number. Loaded when first opened and kept until you close the browser.
- **Keyboard**: with focus in the results, Up and Down move between them, Enter shows or hides details and Escape closes them.
- **Right-click selected text** → "Find movies like “…” on CineDNA".
- **IMDb and Letterboxd** movie pages get a "Movies like this" button (`content/`).

Needs Chrome 116 or newer.

## Load it unpacked

1. Open `chrome://extensions`.
2. Turn on **Developer mode** (top right).
3. Click **Load unpacked** and select this `extension/` folder.
4. Pin CineDNA from the puzzle-piece menu. Change the shortcut at `chrome://extensions/shortcuts`.

After editing files, click the reload icon on the extension's card, and reload any open IMDb or Letterboxd tabs.

The first search can take up to a minute while the free server wakes up. Closing the popup cancels a search in progress; the side panel stays open.

## Use a different server

Open **Settings** from the popup and enter an `https://` address, or `http://localhost:8000` for development. Chrome asks for permission to reach a new host. Movie links open on the same address, so it should serve the web app as well as the API.

## Permissions

| Permission | Why |
| --- | --- |
| `storage` | Saves the server address (synced), and the last search and opened movie details (this browser session only). |
| `sidePanel` | Shows the search in Chrome's side panel. |
| `contextMenus` | Adds the right-click item for selected text. |
| `https://cinedna-hpji.onrender.com/*` | The CineDNA API. |
| `http://localhost/*` | Local development. |
| `https://*/*` (optional) | Not granted at install. Only the one host you enter in Settings is requested. |
| IMDb title and Letterboxd film pages | Where the content scripts add their button. |

**Data sent:** the text you search for (including text you right-click, or a movie title when you press the button on IMDb or Letterboxd) goes to the configured CineDNA server, as do the title, year and TMDB ID of a result whose details you open. Nothing is sent until you ask. Poster thumbnails and streaming service logos load from `image.tmdb.org`. There are no analytics. Trailer and streaming links open YouTube or TMDB only when you click them.

## Develop

```bash
node --test extension/tests
```

## Publish to the Chrome Web Store

1. Bump `version` in `manifest.json` (every upload needs a higher one).
2. Run `extension/package.sh`, which writes `extension/dist/cinedna-extension.zip`.
3. Consider removing `http://localhost/*` from `host_permissions` for the store build: reviewers may ask why it is there. Custom `localhost` servers stop working in that build.
4. Register at the [Chrome Web Store developer dashboard](https://chrome.google.com/webstore/devconsole) (one-time US$5 fee, 2-step verification required).
5. **Add new item** and upload the zip.
6. Store listing: description, category, language, at least one screenshot at 1280×800 or 640×400, a 440×280 small promo tile, and the 128px icon (`icons/icon128.png`).
7. Privacy practices tab: state the single purpose ("find movie recommendations on CineDNA"), justify each permission using the table above, answer No to remote code, declare that search text and website content (the selected text or movie title) are sent to your server, and link a privacy policy URL: https://github.com/sugianand/CineDNA/blob/main/extension/PRIVACY.md (the store build made by `package.sh` drops the localhost permission).
8. Submit for review.

This product uses the TMDB API but is not endorsed or certified by TMDB. Include that notice in the store listing.
