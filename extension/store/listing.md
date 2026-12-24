# Chrome Web Store listing: CineDNA 1.1.0

Copy each block into the matching dashboard field.

## Name (max 45)

```text
CineDNA — movies by vibe
```

## Short description (max 132)

The store takes this from `description` in `manifest.json`; change it there, not in the dashboard.

```text
Describe a vibe or a movie you loved and get recommendations from CineDNA, right from your toolbar.
```

## Detailed description

```text
Know the mood but not the movie? Type "cozy rainy day movie" or "mind-bending sci-fi like Arrival". CineDNA suggests up to 12 films, each with a match score and a short reason.

WAYS TO SEARCH
• Toolbar popup (Alt+Shift+M)
• Side panel beside the page you're reading
• Right-click selected text, such as a movie title
• "Movies like this" button on IMDb and Letterboxd film pages

OPEN A PICK
• Where to stream, rent or buy it in the United States
• Runtime, rating, certification, director, top cast, overview and trailer link

GOOD TO KNOW
• No account, analytics or ads
• The first search can take up to a minute while the free server wakes up
• Scores and reasons are automated and can be wrong
• Streaming data is from JustWatch via TMDB and can change

PRIVACY
Searching, using the right-click item or pressing the button sends your search text, selected text, or the movie's title and year to the CineDNA server, which uses Google's Gemini AI to rank results. Opening a result's details sends its title, year and TMDB ID to the same server. Posters and service logos load from TMDB.

This product uses the TMDB API but is not endorsed or certified by TMDB.

CineDNA is not affiliated with IMDb or Letterboxd.
```

## Category and language

- Category: **Entertainment** (under Lifestyle)
- Language: **English**

## Graphics

| Dashboard field | File |
| --- | --- |
| Store icon (128×128) | `../icons/icon128.png` |
| Screenshots, in number order | `screenshots/1-…png` to `screenshots/5-…png` |
| Small promo tile (440×280) | `promo-small-440x280.png` |
| Marquee promo tile (1400×560) | `marquee-1400x560.png` |

## Privacy practices tab

### Single purpose

```text
Find movie recommendations on CineDNA from a description, a selected title or a movie page, and show details about those movies.
```

### Permission justifications

**storage**

```text
Saves the server address chosen in Settings (synced), and the last search, its results and opened movie details (current browser session only) so reopening the popup shows them without asking again.
```

**sidePanel**

```text
Shows the movie search and results in Chrome's side panel, next to the current page.
```

**contextMenus**

```text
Adds one right-click item, shown only when text is selected: "Find movies like … on CineDNA".
```

**Host permission: https://cinedna-hpji.onrender.com/\***

```text
The CineDNA API. The extension sends searches to it and receives movie results, and requests streaming and movie details when the user opens a result.
```

**Optional host permission: https://\*/\*** (declared in the manifest, so expect to be asked)

```text
Not granted at install. Lets a user who runs their own CineDNA server enter its address in Settings; only that one host is then requested, with Chrome's permission prompt.
```

**Content script: https://www.imdb.com/title/\***

```text
Adds a "Movies like this" button to film pages. It reads that page's movie title and year, and sends them only when the button is pressed.
```

**Content script: https://letterboxd.com/film/\***

```text
Adds a "Movies like this" button to film pages. It reads that page's movie title and year, and sends them only when the button is pressed.
```

### Remote code

**No, I am not using remote code.** All scripts are in the package; the server returns JSON data only.

### Data usage

Tick:

- **Website content**: text the user selects and right-clicks, and the movie title and year from an IMDb or Letterboxd page when the button is pressed.

Leave unticked: personally identifiable, health, financial, authentication, personal communications, location, web history and user activity. The extension collects no URLs, browsing history, account details, or click/keystroke logs. Opening a result only requests that movie's details.

The dashboard has no "search query" category. Typed searches are disclosed in the description and privacy policy.

What is sent to the CineDNA server:

- search text, selected text, or a movie title and year (answered using TMDB and Google Gemini);
- when the user opens a result's details, that movie's title, year and TMDB ID (answered using TMDB).

Certify all three:

- I do not sell or transfer user data to third parties, outside of the approved use cases.
- I do not use or transfer user data for purposes unrelated to the item's single purpose.
- I do not use or transfer user data to determine creditworthiness or for lending purposes.

## Links

- Privacy policy URL: https://github.com/sugianand/CineDNA/blob/main/extension/PRIVACY.md
- Support URL: https://github.com/sugianand/CineDNA/issues

## TMDB attribution (keep in the description)

```text
This product uses the TMDB API but is not endorsed or certified by TMDB.
```
