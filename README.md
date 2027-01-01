# CineDNA

Discover movies by how they feel, not just by genre.

CineDNA is a React + FastAPI movie recommendation prototype. It combines hand-curated Movie DNA profiles with a broader, live TMDB candidate catalog for title and vibe searches when a free TMDB API Read Access Token is configured. The current natural-language interpreter and generated Movie DNA profiles are **heuristic/rule-based**, not yet an LLM or vector-search system. Without the token, only the small offline catalog is available.

## Deploy on Vercel

Import `sugianand/CineDNA` as **one Vercel project**. Set **Root Directory** to
the repository root (`.`), not `frontend` or `backend`, select the **Vite**
framework preset, and use **Node.js 22.x**. The root `vercel.json` supplies:

| Setting | Value |
| --- | --- |
| Install command | `npm --prefix frontend ci --no-audit --no-fund` |
| Build command | `npm --prefix frontend run build` |
| Output directory | `frontend/dist` |
| Python runtime | 3.12, pinned in `.python-version` |
| Python dependencies | Root `requirements.txt` directly lists the backend's pinned dependencies; CI checks both files stay in sync |

The React SPA is served as static assets. `api/index.py` exports the existing
FastAPI ASGI app without starting Uvicorn or binding a port. API rewrites precede
the catch-all `/index.html` rewrite, so client-side URLs can be refreshed and
API requests still return JSON. Existing `/health`, `/movies`, `/search`,
`/docs`, `/redoc`, and `/openapi.json` backend URLs are also routed to the function.
The Python bundle excludes frontend files and tests. Its duration budget is
30 seconds; TMDB requests already use bounded timeouts and an offline fallback.

### Environment variables

Set these in **Vercel → Project Settings → Environment Variables**, choosing
Production and Preview as appropriate, then deploy or redeploy:

| Variable | Required? | Purpose / Vercel value |
| --- | --- | --- |
| `TMDB_READ_TOKEN` | For the live catalog | TMDB **API Read Access Token** (bearer token). Server-side secret. Without it, the bundled offline catalog still works. |
| `GEMINI_API_KEY` | For AI search | Free Google AI Studio key. Gemini reads the request, suggests candidates and reranks them against the person's words. Without it, search uses the rule-based Movie DNA matcher. |
| `VITE_API_URL` | No | Leave **unset** for this deployment so requests use the same origin. For a separate API only, use its origin without a trailing slash or `/api`. Vite embeds this public value at build time. Remove any old Render URL and rebuild. |
| `CORS_ORIGINS` | No | Not needed: the API is public and read-only, so it answers any origin (without cookies or credentials). |
| `VERCEL_GIT_COMMIT_SHA` | Automatic | Vercel Git deployment metadata, used by `/api/health` as `revision`; do not enter manually. Non-Git deployments can report `local`. |
| `RENDER_GIT_COMMIT` | Legacy / automatic | Render revision fallback; do not migrate this variable to Vercel. |
| `PORT` | Docker only | Uvicorn port, defaults to `10000` in the Dockerfile. Unnecessary on Vercel. |

`OPENAI_API_KEY` and `OPENAI_MODEL` appeared in the old backend example file but
are not read anywhere in the application. No OpenAI key, model setting, database,
or storage service is required. The example files now list only used settings.
The app does not automatically load `.env` files; for local API development,
export the values in your shell or pass `--env-file .env` to Uvicorn.

### Verify and switch from Render

1. Deploy a Vercel preview with `TMDB_READ_TOKEN` configured if live search is needed.
2. Check `/api/health`: `status` should be `ok`, `tmdb_enabled` should match your
   token configuration, and `revision` should match the deployed Git commit.
3. Test a title search, a vibe search, and opening/refreshing a shared movie URL.
   Check `/docs` and confirm an unknown `/api/...` URL returns an API 404, not HTML.
4. Promote the verified deployment or merge the migration branch and deploy `main`.
   Update any custom domain/DNS and public links to the Vercel project.
5. After checking the production site, retire the old Render services separately.

There is no persistent server-side file storage or database to migrate: the
catalog is Python data bundled with the function, and recent searches are stored
in browser `localStorage`. Browser history stays with its origin, so a new domain
starts with empty recent searches. The Dockerfile and `render.yaml` remain as
optional fallback deployments; Vercel does not use their ports, URLs, or services.

References: [Vite SPA rewrites](https://vercel.com/docs/frameworks/frontend/vite)
and [Python ASGI functions in /api](https://vercel.com/docs/functions/runtimes/python/api-directory).

## Deploy on Render

The live app runs as one Render web service (`render.yaml`, Docker) that serves
both the API and the built frontend. The Render GitHub app is installed on this
repository and Auto-Deploy is set to **On Commit**, so every push to `main`
deploys automatically. Set `TMDB_READ_TOKEN` and `GEMINI_API_KEY` in the
service's Environment settings. `/api/health` reports the deployed commit as
`revision`.

## Link previews

`frontend/index.html` carries the Open Graph and Twitter card tags, with
`frontend/public/og-image.png` as the image (regenerate it with
`python frontend/scripts/make-og-image.py`). When FastAPI serves the built
frontend, as on Render, it rewrites those tags for `/?movie=` and `/?q=` links
so they unfurl as that movie or search. Set `PUBLIC_URL` if the site moves from
`https://cinedna-hpji.onrender.com`, and update the absolute URLs in
`index.html` to match. Static hosting, including the Vercel setup above, serves
the default tags for every link.

## Local development

Backend (Python 3.12+):

```bash
cd backend
python -m venv .venv
# Activate your virtual environment.
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Frontend (Node.js 22+, separate terminal):

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api` requests to the backend.

Docker (optional):

```bash
docker build -t cinedna .
docker run --rm -p 10000:10000 cinedna
```

Open `http://localhost:10000` to see the combined site.

Run API smoke tests from the `backend` directory:

```bash
python -m unittest discover -s tests -v
```

Run Vercel entrypoint smoke tests from the repository root after installing the
root `requirements.txt`:

```bash
python -m unittest discover -s tests -v
```

## API

- `GET /api/health`: service health and catalog size
- `GET /api/movies`: starter catalog
- `POST /api/search`: recommendations for a natural-language query. Body: `query`, `mode` (`auto`, `vibe` or `title`), `limit` (1-60, default 6) and optional `reference_movie`. In `auto` mode, supplying a reference movie requests recommendations based on its DNA, even if the query matches a title exactly. Explicit `title` mode still looks up titles. Title matches stop at 20. A vibe search with `limit` above 20 also draws on deeper TMDB discovery: the AI-ranked picks come first and scores never rise down the list. It returns fewer than asked when there are not enough relevant films. When the query names an Indian language, the extra films are limited to it, and Indian searches accept films with fewer TMDB votes (40 rather than 300).
- `POST /api/for-you`: picks from `liked` and `disliked` movie profiles, `limit` 1-60 (default 12), never including a rated movie.
- `GET /api/poster-pool`: up to about 1,000 top-rated titles for the landing page's poster wall (South Indian films, Hollywood films and TV shows). Returns `{"items": [...], "count": n, "built_at": "<ISO 8601>" | null, "ready": bool}`; each item has `id`, `title`, `year`, `kind` (`movie` or `tv`), `group` (`south-indian`, `hollywood` or `tv`) and `poster_url`. The order is not random, so clients shuffle it. The pool is built in the background, cached in memory and in the temp directory, and refreshed daily. Until it is ready, or without `TMDB_READ_TOKEN`, the response is empty with `ready: false`.
- `GET /api/similar?title=&year=&source_id=&limit=20`: up to `limit` (1-30) suggestions for one movie, TMDB's recommendations first and then its similar titles. Returns the same list of movie profiles as `/api/trending`; `[]` for an unknown movie or without `TMDB_READ_TOKEN`.
- `GET /api/providers?title=&year=&source_id=&region=US`: where to watch a movie. Returns `{"region", "link", "providers": [{"name", "kind": "stream"|"free"|"rent"|"buy", "logo_url", "url"}], "available"}`. `url` opens that service's own search page for the title (it is `null` for a service CineDNA has no link for, and for Amazon and Apple it follows the region's storefront). `link` is TMDB's watch page, kept for attribution and as the fallback. Listings come from JustWatch via TMDB.
- `GET /docs`: interactive API documentation

## Roadmap

Add LLM-based query understanding, semantic embeddings, more movies, poster art, and personalized recommendations.
