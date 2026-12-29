"""Direct "watch this title here" links for streaming providers.

TMDB (JustWatch data) names the services that carry a movie but gives no link
into any of them, only a TMDB watch page. These are each service's own search
page for the title, so one click lands on the service. A provider that is not
listed gets ``None`` and the frontend falls back to the TMDB page.
"""
from __future__ import annotations

import re
from urllib.parse import quote, quote_plus

# Amazon sells video from a different storefront in these countries.
_AMAZON_HOSTS = {
    "AU": "www.amazon.com.au", "BR": "www.amazon.com.br", "CA": "www.amazon.ca",
    "DE": "www.amazon.de", "ES": "www.amazon.es", "FR": "www.amazon.fr",
    "GB": "www.amazon.co.uk", "IN": "www.amazon.in", "IT": "www.amazon.it",
    "JP": "www.amazon.co.jp", "MX": "www.amazon.com.mx",
}

# ``{q}`` is a query-string value, ``{p}`` a path segment, ``{qy}`` the title
# followed by the release year.
_TEMPLATES = {
    "netflix": "https://www.netflix.com/search?q={q}",
    "amazon": "https://{amazon}/s?k={q}&i=instant-video",
    "apple": "https://tv.apple.com/{storefront}search?term={q}",
    "disney": "https://www.disneyplus.com/browse/search?q={q}",
    "max": "https://play.hbomax.com/search?q={q}",
    "hulu": "https://www.hulu.com/search?q={q}",
    "peacock": "https://www.peacocktv.com/watch/search?q={q}",
    "paramount": "https://www.paramountplus.com/search/?q={q}",
    "youtube": "https://www.youtube.com/results?search_query={qy}",
    "youtubetv": "https://tv.youtube.com/search/{p}",
    "googleplay": "https://play.google.com/store/search?q={q}&c=movies",
    "fandango": "https://athome.fandango.com/content/browse/search?searchString={q}",
    "tubi": "https://tubitv.com/search/{p}",
    "pluto": "https://pluto.tv/search?query={q}",
    "crunchyroll": "https://www.crunchyroll.com/search?q={q}",
    "plex": "https://watch.plex.tv/search?q={q}",
    "roku": "https://therokuchannel.roku.com/search/{p}",
    "mubi": "https://mubi.com/en/search/films?query={q}",
    "criterion": "https://www.criterionchannel.com/search?q={q}",
    "amcplus": "https://www.amcplus.com/search?q={q}",
    "starz": "https://www.starz.com/us/en/search?q={q}",
    "mgmplus": "https://www.mgmplus.com/search?q={q}",
    "shudder": "https://watch.shudder.com/search?q={q}",
    "kanopy": "https://www.kanopy.com/en/search?q={q}",
    "hoopla": "https://www.hoopladigital.com/search?q={q}",
    "spectrum": "https://ondemand.spectrum.net/search?q={q}",
    "aha": "https://www.aha.video/search?q={q}",
    "sunnxt": "https://www.sunnxt.com/search?q={q}",
    "hotstar": "https://www.hotstar.com/in/explore?search_query={q}",
    "zee5": "https://www.zee5.com/search?q={q}",
    "sonyliv": "https://www.sonyliv.com/search?q={q}",
    "erosnow": "https://erosnow.com/search?q={q}",
    "hoichoi": "https://www.hoichoi.tv/search?q={q}",
    "mxplayer": "https://www.mxplayer.in/search?q={q}",
    "vi": "https://moviesandtv.myvi.in/search?q={q}",
    "manoramamax": "https://www.manoramamax.com/search?q={q}",
    "simplysouth": "https://simplysouth.tv/search?q={q}",
    "vix": "https://vix.com/es-es/search?q={q}",
    "fawesome": "https://fawesome.tv/search?q={q}",
    "bbc": "https://www.bbc.co.uk/iplayer/search?q={q}",
}

_ALIASES = {
    "netflix": ("netflix", "netflix kids"),
    "amazon": (
        "amazon prime video", "amazon video", "prime video", "amazon",
        "amazon prime",
    ),
    "apple": ("apple tv", "apple tv plus", "apple tv store", "apple itunes"),
    "disney": ("disney plus",),
    "max": ("max", "hbo max"),
    "hulu": ("hulu",),
    "peacock": ("peacock",),
    "paramount": ("paramount plus",),
    "youtube": ("youtube", "youtube free"),
    "youtubetv": ("youtube tv",),
    "googleplay": ("google play movies", "google play"),
    "fandango": ("fandango at home", "vudu"),
    "tubi": ("tubi", "tubi tv"),
    "pluto": ("pluto tv",),
    "crunchyroll": ("crunchyroll",),
    "plex": ("plex", "plex channel"),
    "roku": ("roku", "the roku channel", "roku channel"),
    "mubi": ("mubi",),
    "criterion": ("criterion channel", "the criterion channel"),
    "amcplus": ("amc plus",),
    "starz": ("starz",),
    "mgmplus": ("mgm plus",),
    "shudder": ("shudder",),
    "kanopy": ("kanopy",),
    "hoopla": ("hoopla",),
    "spectrum": ("spectrum on demand", "spectrum"),
    "aha": ("aha",),
    "sunnxt": ("sun nxt", "sunnxt"),
    "hotstar": ("jiohotstar", "hotstar", "disney hotstar", "disney plus hotstar"),
    "zee5": ("zee5",),
    "sonyliv": ("sony liv", "sonyliv"),
    "erosnow": ("eros now", "erosnow"),
    "hoichoi": ("hoichoi",),
    "mxplayer": ("mx player", "amazon mx player"),
    "vi": ("vi movies and tv",),
    "manoramamax": ("manoramamax",),
    "simplysouth": ("simply south",),
    "vix": ("vix",),
    "fawesome": ("fawesome",),
    "bbc": ("bbc iplayer",),
}
_BY_NAME = {name: key for key, names in _ALIASES.items() for name in names}

# Add-on subscriptions are watched inside the store that sells them.
_CHANNEL_HOSTS = (
    ("amazon channel", "amazon"),
    ("apple tv channel", "apple"),
    ("roku premium channel", "roku"),
)
# Plan names that don't change where the title is found, longest first.
_PLAN_SUFFIXES = (
    "standard with ads", "basic with ads", "free with ads", "premium plus",
    "with ads", "essential", "premium", "free",
)


def _normalize(name: str) -> str:
    text = name.casefold().replace("+", " plus ")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def provider_key(name: str) -> str | None:
    """Map a TMDB provider name, with any plan or channel suffix, to a service."""
    normalized = _normalize(name)
    for suffix, host in _CHANNEL_HOSTS:
        if normalized.endswith(f" {suffix}"):
            return host
    while normalized:
        if normalized in _BY_NAME:
            return _BY_NAME[normalized]
        for suffix in _PLAN_SUFFIXES:
            if normalized.endswith(f" {suffix}"):
                normalized = normalized[: -len(suffix) - 1]
                break
        else:
            return None
    return None


def provider_url(
    name: str, title: str, year: int | None = None, region: str = "US",
) -> str | None:
    """Return the service's own search page for a title, or None if unknown."""
    key = provider_key(name)
    title = " ".join((title or "").split())
    if key is None or not title:
        return None
    region = region.upper()
    # A slash would split a path segment even when percent-encoded on some sites.
    segment = " ".join(title.replace("/", " ").split())
    return _TEMPLATES[key].format(
        q=quote_plus(title) if key != "apple" else quote(title, safe=""),
        qy=quote_plus(f"{title} {year}" if year else title),
        p=quote(segment, safe=""),
        amazon=_AMAZON_HOSTS.get(region, "www.amazon.com"),
        storefront="" if region == "US" else f"{region.lower()}/",
    )
