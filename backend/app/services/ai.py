from __future__ import annotations

import re
import unicodedata
from datetime import date
from difflib import SequenceMatcher
from functools import lru_cache
from typing import Dict, List, Tuple

from app.models import MovieDNA, SearchIntent
from app.services.scoring import INDIAN_LANGUAGES, dimension_distance, matching_preferences
from app.services.tmdb import LANGUAGE_WORDS, requested_languages


FAST_PACING_TERMS = (
    "fast", "fast paced", "fast-paced", "faster",
    "high energy", "high-energy", "energetic", "quick paced", "quick-paced",
)
RELAXED_TONE_TERMS = (
    "relaxing", "calm", "calming", "gentle", "laid back", "laid-back",
)
SLOW_PACING_TERMS = (
    "slow", "slow burn", "slow-burn", "slower", "deliberate", "deliberately paced",
) + RELAXED_TONE_TERMS
LIGHT_TONE_TERMS = (
    "feel good", "feel-good", "lighthearted", "lighter", "lighter tone",
    "uplifting", "comforting", "easy watch", "cozy", "cosy", "heartwarming",
    "wholesome", "warm hearted", "warm-hearted",
) + RELAXED_TONE_TERMS
ROM_COM_TERMS = (
    "rom com", "rom coms", "romcom", "romcoms",
    "romantic comedy", "romantic comedies",
)
DATE_NIGHT_TERMS = ("date night", "date-night")
ACTION_COMEDY_TERMS = ("action comedy", "action comedies")
FAMILY_AUDIENCE_TERMS = (
    "family friendly", "kid friendly", "child friendly", "children friendly",
    "kids movie", "kids movies", "children's movie", "children's movies",
    "for kids", "for children", "safe for kids", "safe for children",
    "suitable for kids", "suitable for children",
)
TRUE_STORY_TERMS = (
    "true story", "true stories", "based on a true story",
    "based on true stories", "true event", "true events",
    "based on true events", "actual event", "actual events",
    "based on actual events", "inspired by actual events",
    "based on real events", "inspired by real events",
    "based on real life", "inspired by real life",
    "real story", "real stories", "real life story", "real life stories",
)
LAUGHTER_TERMS = (
    "laugh", "laughs", "laughing", "laugh out loud", "laugh-out-loud",
)
COMING_OF_AGE_TERMS = (
    "coming of age", "growing up", "coming into adulthood", "self discovery",
    "finding yourself", "personal growth",
)
VIOLENCE_TERMS = ("violence", "violent", "nonviolent")
GENRE_INTENSITY_RULES = {
    "comedy": (
        "humor",
        ("funny", "humor", "hilarious") + LAUGHTER_TERMS,
    ),
    "romance": ("romance", ("romantic",)),
    "mystery": ("mystery", ("mysterious",)),
}
SUSPENSE_TERMS = (
    "suspense", "suspenseful", "tense", "thrilling", "edge of my seat", "edge-of-my-seat",
)
MILD_PREFIXES = (
    "a little bit of", "a tiny bit of", "a little bit", "a tiny bit",
    "a touch of", "a hint of", "a bit of", "a little", "a bit",
    "a few", "somewhat", "slightly", "mildly", "kind of", "kinda",
)
LOW_PREFERENCE_PREFIXES = (
    "not a lot of", "not much", "hardly any", "barely any",
    "without a lot of", "without much",
    "low", "minimal", "minimum", "very little",
)
COMPACT_NEGATED_TERMS = ("nonviolent",)
POSITIVE_TRAIT_TARGET = 75
INTENSIFIED_TRAIT_TARGET = 85
REFERENCE_MODIFIER_TERMS = (
    "but", "with", "without", "except", "more", "less",
    "darker", "lighter", "funnier", "slower", "faster", "different",
)

DECADE_WORDS = {
    "noughties": 2000,
    "aughts": 2000,
    "thirties": 1930,
    "forties": 1940,
    "fifties": 1950,
    "sixties": 1960,
    "seventies": 1970,
    "eighties": 1980,
    "nineties": 1990,
}

_DECADE_REFERENCE_PATTERN = (
    r"(?:(?:19|20)\d{2}\s*s|(?:the\s+)?[01]0\s*s|"
    r"(?:the\s+)?[3-9]\d\s*s|"
    + "|".join(DECADE_WORDS)
    + r")"
)

DECADE_SEGMENTS = {
    "early": (0, 3),
    "mid": (4, 6),
    "late": (7, 9),
}

CENTURY_BOUNDS = {
    "19th": (1801, 1900),
    "nineteenth": (1801, 1900),
    "20th": (1901, 2000),
    "twentieth": (1901, 2000),
    "21st": (2001, 2100),
    "twenty first": (2001, 2100),
}

_STRICT_MIN_BOUNDARY_TERM_PATTERN = (
    r"after|post|newer\s+than|later\s+than|subsequent\s+to"
)
_STRICT_MAX_BOUNDARY_TERM_PATTERN = (
    r"before|pre|older\s+than|earlier\s+than|prior\s+to"
)
_INCLUSIVE_MIN_SUFFIX_TERM_PATTERN = (
    r"later|newer|after|forwards?|onwards?"
)
_INCLUSIVE_MAX_SUFFIX_TERM_PATTERN = r"earlier|older|before"

_RELATIVE_AGE_WORD_VALUES = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}
_RELATIVE_AGE_PATTERN = (
    r"(?:[1-9]\d?|(?:a\s+)?couple(?:\s+of)?|(?:a\s+)?few|"
    r"(?:half\s+(?:a\s+)?|a\s+)?dozen|a|"
    r"(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)"
    r"(?:\s+(?:one|two|three|four|five|six|seven|eight|nine))?|"
    r"one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen)"
)
_RELATIVE_YEAR_UNIT_PATTERN = r"(?:years?|yrs?)"
_ROLLING_WINDOW_KIND_PATTERN = (
    r"(?:this\s+past|last|past|previous|prior|latest|most\s+recent)"
)

DIMENSION_RULES: Dict[str, Tuple[str, ...]] = {
    "emotional_intensity": (
        "emotional", "moving", "heartfelt", "sad", "cry", "intense", "powerful",
        "tearjerker", "tear jerker",
    ),
    "narrative_complexity": (
        "complex", "complicated", "mind bending", "mind-bending", "cerebral", "confusing",
        "thought provoking", "thought-provoking", "intellectual", "smart",
    ),
    "visual_spectacle": (
        "beautiful", "visual", "cinematic", "spectacle", "epic", "visually stunning",
        "gorgeous", "big screen", "big-screen",
    ),
    "pacing": FAST_PACING_TERMS + SLOW_PACING_TERMS,
    "mystery": ("mystery", "mysterious", "detective", "whodunit", "suspenseful"),
    "romance": (
        "romance", "romantic", "love story",
    ) + ROM_COM_TERMS + DATE_NIGHT_TERMS,
    "darkness": ("dark", "bleak", "grim", "scary", "disturbing") + LIGHT_TONE_TERMS,
    "humor": (
        "funny", "comedy", "humor", "hilarious", "fun",
    ) + ROM_COM_TERMS + ACTION_COMEDY_TERMS + LAUGHTER_TERMS,
    "plot_twists": (
        "twist", "twists", "twisty", "unpredictable", "shocking", "surprising",
    ),
    "action": (
        "action", "fight", "fights", "fighting", "explosive", "combat",
    ) + ACTION_COMEDY_TERMS + VIOLENCE_TERMS,
    "character_depth": (
        "character driven", "character-driven", "deep characters", "strong characters",
        "character focused", "character-focused", "character study", "character studies",
        "complex characters", "nuanced characters", "well developed characters",
        "well-developed characters",
    ) + COMING_OF_AGE_TERMS,
    "world_building": (
        "world building", "world-building", "worldbuilding", "immersive world", "big world",
    ),
    "dialogue_density": (
        "dialogue", "talky", "conversation", "dialogue heavy", "dialogue-heavy",
    ),
    "rewatchability": (
        "rewatchable", "rewatch", "easy watch", "comfort movie", "comforting",
    ),
}

NEGATED_THEME_ALIASES = {
    "mysterious": "mystery",
    "detective": "mystery",
    "whodunit": "mystery",
    "romantic": "romance",
    "love story": "romance",
    "funny": "comedy",
    "humor": "comedy",
    "hilarious": "comedy",
}

THEME_VOCAB = {
    "family", "time", "space", "survival", "identity", "memory", "guilt", "reality",
    "morality", "justice", "crime", "deception", "murder", "greed", "friendship",
    "education", "mythology", "power", "destiny", "religion", "war", "love",
    "trauma", "truth", "dreams", "language", "grief", "communication", "action", "animation",
    "comedy", "documentary", "fantasy", "history", "horror", "music", "mystery",
    "romance", "thriller", "science fiction", "western", "family friendly",
    # Story hooks people search for that are TMDB keywords rather than genres.
    "time travel", "time loop", "revenge", "zombie", "dystopia", "artificial intelligence",
    "serial killer", "road trip", "heist", "con artist", "survival horror", "alien invasion",
    "post apocalyptic", "high school", "underdog", "sports", "boxing", "spy", "vampire",
}

THEME_ALIASES = {
    "action": ACTION_COMEDY_TERMS + VIOLENCE_TERMS,
    "adventure": ("adventurous", "adventures"),
    "animation": ("animated", "cartoon", "cartoons", "anime"),
    "biography": (
        "biographical", "biographical drama", "biopic", "biopics",
    ) + TRUE_STORY_TERMS,
    "comedy": (
        ROM_COM_TERMS + ACTION_COMEDY_TERMS + LAUGHTER_TERMS + ("comedies",)
    ),
    "documentary": ("documentaries", "nonfiction", "non fiction"),
    "drama": ("dramatic", "dramas"),
    "family friendly": FAMILY_AUDIENCE_TERMS,
    "fantasy": ("magical", "magic", "fantasies"),
    "history": (
        "historical", "period drama", "period dramas", "period film",
        "period films", "period piece", "period pieces", "costume drama",
        "costume dramas",
    ),
    "horror": ("scary", "spooky", "frightening", "horrors"),
    "identity": COMING_OF_AGE_TERMS,
    "music": ("musical", "musicals"),
    "mystery": ("mysteries",),
    "romance": ROM_COM_TERMS + DATE_NIGHT_TERMS + ("romances",),
    "science fiction": ("sci fi", "scifi", "space opera"),
    "superhero": (
        "super hero", "super heroes", "comic book movie", "comic book movies",
        "comic book film", "comic book films",
    ),
    "thriller": SUSPENSE_TERMS + ("thrillers",),
    "western": ("westerns", "cowboy movie", "cowboy movies"),
}

COUNTRY_ALIASES = {
    "Argentina": ("argentina", "argentine", "argentinian"),
    "Australia": ("australia", "australian"),
    "Brazil": ("brazil", "brazilian"),
    "Canada": ("canada", "canadian"),
    "China": ("china", "chinese"),
    "Denmark": ("denmark", "danish"),
    "France": ("france", "french"),
    "Germany": ("germany", "german"),
    "Hong Kong": ("hong kong",),
    "India": (
        "india", "indian", "bollywood", "hindi", "telugu", "tamil", "malayalam",
        "kannada", "bengali", "marathi", "punjabi", "gujarati", "tollywood",
        "kollywood", "mollywood", "sandalwood",
    ),
    "Ireland": ("ireland", "irish"),
    "Italy": ("italy", "italian"),
    "Japan": ("japan", "japanese", "anime"),
    "Mexico": ("mexico", "mexican"),
    "New Zealand": ("new zealand", "new zealander"),
    "Nigeria": ("nigeria", "nigerian", "nollywood"),
    "Norway": ("norway", "norwegian"),
    "Poland": ("poland", "polish"),
    "South Africa": ("south africa", "south african"),
    "South Korea": ("south korea", "korean", "south korean"),
    "Spain": ("spain", "spanish"),
    "Sweden": ("sweden", "swedish"),
    "Turkey": ("turkey", "turkish"),
    "United Kingdom": (
        "united kingdom", "uk", "u.k.", "britain", "british",
    ),
    "USA": (
        "usa", "united states", "american", "hollywood", "u.s.", "the us",
    ),
}

CASE_SENSITIVE_COUNTRY_ALIASES = {
    # Normalizing case would make these indistinguishable from the pronoun in
    # requests such as "show us movies". Keep the common uppercase country
    # abbreviation without turning ordinary audience language into a filter.
    "USA": ("US movie", "US movies", "US film", "US films"),
}

NEGATION_PREFIX = (
    r"(?:without|no|non|neither|avoid(?:ing)?|exclud(?:e|ing)|"
    r"skip(?:ping)?|leave\s+out|not|except|"
    r"other\s+than|outside(?:\s+of)?|anything\s+but|"
    r"(?:do\s+not|don\s+t)\s+(?:want|like|include|show(?:\s+me)?))"
)

# Everyday ways to turn something down. Apostrophes are normalized to spaces,
# and people often leave them out, so "isn't" can arrive as "isn t" or "isnt".
# These also appear in plot descriptions ("nothing to lose", "isn't what it
# seems"), so they only negate the preference that directly follows them.
_WATCH_VERB = r"(?:\s+to\s+(?:watch|see)|\s+(?:watching|seeing))?"
_DISLIKE_PREFIX = (
    r"(?:(?:do(?:es)?\s+not|don\s*t|doesn\s*t)\s+(?:really\s+)?"
    r"(?:want|like|include|enjoy|feel\s+like|show(?:\s+me)?)"
    rf"{_WATCH_VERB}|"
    r"not\s+(?:really\s+)?(?:in\s+the\s+mood\s+for|in\s+the\s+mood|"
    r"looking\s+for|looking|interested\s+in|into|up\s+for|a\s+(?:big\s+)?fan\s+of)"
    rf"{_WATCH_VERB}|"
    r"(?:can\s*not|can\s*t)\s+stand|(?:i|we|he|she|they)\s+hate[sd]?|"
    r"(?:tired|sick)\s+of|no\s+more)"
)
DIRECT_NEGATION_PREFIX = (
    r"(?:nothing|(?:is|are|was|were)n\s*t|"
    rf"{_DISLIKE_PREFIX})"
)
_NEGATED_QUANTIFIER = r"(?:a|an|any|anything|something|another|too\s+much|from)"


def _normalize_text(value: str) -> str:
    output = []
    last_base_is_latin = False
    for char in unicodedata.normalize("NFKD", value.casefold()):
        category = unicodedata.category(char)
        if category.startswith("M"):
            if not last_base_is_latin:
                output.append(char)
        elif category.startswith(("L", "N")):
            output.append(char)
            last_base_is_latin = "LATIN" in unicodedata.name(char, "")
        else:
            output.append(" ")
            last_base_is_latin = False

    return " ".join("".join(output).split())


def _contains_term(query: str, term: str) -> bool:
    normalized_term = _normalize_text(term)
    return bool(normalized_term) and f" {normalized_term} " in f" {query} "


# Allow recognizable origin/language words between "new" and the type of
# film, without treating arbitrary words about the plot as a release cue.
_RELEASE_ORIGIN_PATTERN = "|".join(map(re.escape, sorted({
    *LANGUAGE_WORDS,
    *(_normalize_text(alias) for aliases in COUNTRY_ALIASES.values() for alias in aliases),
})))
_RECENT_RELEASE_PATTERNS = (
    r"\b(?:latest|newest|most\s+recent|recent|new)\s+"
    rf"(?:(?:{_RELEASE_ORIGIN_PATTERN})\s+)?"
    r"(?:(?:(?:action|adventure|animated|comedy|crime|documentary|drama|fantasy|"
    r"historical|horror|mystery|romance|romantic\s+comedy|science\s+fiction|"
    r"sci\s*fi|thriller|war|western)\s+)?(?:movies?|films?|releases?)"
    # These genre plurals can stand in for "movies" on their own.
    r"|comedies|documentaries|dramas|mysteries|musicals|thrillers|westerns)\b",
    r"\b(?:recently|newly|just)\s+released"
    r"(?:\s+[a-z0-9]+){0,3}\s+(?:movies?|films?)\b",
    r"\b(?:movies?|films?)\s+(?:recently|newly|just)\s+released\b",
    r"\b(?:movies?|films?)\s+"
    r"(?:(?:that|which)\s+)?(?:(?:are|were)\s+)?"
    r"(?:released|made)\s+(?:recently|lately|just\s+now)\b",
)


def _plural_theme_alias(term: str) -> str | None:
    """Return a conservative English plural for a normalized theme term."""
    head, separator, word = term.rpartition(" ")
    if word.endswith("s") and not word.endswith("ss"):
        return None
    if re.search(r"[^aeiou]y$", word):
        plural = f"{word[:-1]}ies"
    elif word.endswith(("s", "x", "z", "ch", "sh")):
        plural = f"{word}es"
    else:
        plural = f"{word}s"
    return f"{head}{separator}{plural}"


def _most_specific_term(query: str, terms: Tuple[str, ...]) -> str | None:
    normalized_query = f" {_normalize_text(query)} "
    matches = []
    for term in terms:
        normalized_term = _normalize_text(term)
        position = normalized_query.find(f" {normalized_term} ")
        if normalized_term and position >= 0:
            matches.append((position, -len(normalized_term), term))

    return min(matches)[2] if matches else None


def _term_spans(query: str, term: str) -> List[Tuple[int, int]]:
    normalized_term = _normalize_text(term)
    if not normalized_term:
        return []
    pattern = rf"(?<!\w){re.escape(normalized_term)}(?!\w)"
    return [match.span() for match in re.finditer(pattern, query)]


def _title_base(title: str) -> str:
    return re.split(r":|\s[-–—]\s", title, maxsplit=1)[0].strip()


_TOPIC_REQUEST = re.compile(r"^(?:(?:a|some|any)\s+)?(?:movies?|films?)\s+about\s+")


def is_topic_request(query: str) -> bool:
    """Identify explicit recommendation prompts about a subject."""
    return bool(_TOPIC_REQUEST.match(_normalize_text(query)))


def _reference_cue_end(query: str) -> int | None:
    topic = _TOPIC_REQUEST.match(query)
    cue_patterns = (
        r"(?:^|\b(?:movie|movies|film|films|something|anything|one)\s+)like\s+",
        r"\bsimilar\s+to\s+",
        r"\bsame\s+(?:vibe|dna|feel)\s+as\s+",
    )
    if topic:
        cue_patterns += (r"(?<!not )(?<!not at all )\blike\s+",)
    for pattern in cue_patterns:
        match = re.compile(pattern).search(query, topic.end() if topic else 0)
        if match:
            return match.end()
    return None


def _reference_hint(query: str) -> str:
    start = _reference_cue_end(query)
    if start is None:
        return ""
    return re.split(
        r"\s+(?:but|with|without|except|and|more|less)\b|[,;]",
        query[start:],
        maxsplit=1,
    )[0].strip()


def _reference_list_hints(query: str) -> List[Tuple[str, int]]:
    """Return coordinated title hints after an explicit reference cue."""
    start = _reference_cue_end(query)
    if start is None:
        return []

    clause = query[start:]
    modifier = re.search(
        r"\s+(?:but|with|without|except)\b|\s+and\s+(?:more|less)\b|;",
        clause,
    )
    if modifier:
        clause = clause[:modifier.start()]

    hints = []
    cursor = 0
    for part in re.split(r"\s*(?:,|\band\b|\bor\b)\s*", clause):
        hint = part.strip()
        if not hint:
            continue
        local_start = clause.find(hint, cursor)
        hints.append((hint, start + local_start))
        cursor = local_start + len(hint)
    return hints


def _fuzzy_title_variants(movie: MovieDNA) -> set[str]:
    variants = {
        _normalize_text(candidate)
        for candidate in (
            movie.title,
            movie.original_title or "",
            _title_base(movie.title),
            _title_base(movie.original_title or ""),
        )
        if candidate
    }
    variants.update(
        re.sub(r"^(?:a|an|the)\s+", "", variant)
        for variant in tuple(variants)
    )
    return {variant for variant in variants if len(variant) >= 4}


def _fuzzy_reference_match(
    hint: str,
    movies: List[MovieDNA],
    excluded_identities: set[Tuple[str, int]],
) -> MovieDNA | None:
    fuzzy_matches = []
    for movie in movies:
        identity = (movie.title.casefold(), movie.year)
        if identity in excluded_identities:
            continue
        variants = _fuzzy_title_variants(movie)
        if variants:
            fuzzy_matches.append((
                max(
                    SequenceMatcher(None, hint, variant).ratio()
                    for variant in variants
                ),
                movie,
            ))
    fuzzy_matches.sort(key=lambda match: match[0])
    if not fuzzy_matches:
        return None

    best_score, best_movie = fuzzy_matches[-1]
    next_score = fuzzy_matches[-2][0] if len(fuzzy_matches) > 1 else 0.0
    if best_score < 0.8 or best_score - next_score < 0.05:
        return None
    return best_movie


def _find_title_matches(
    normalized_query: str,
    movies: List[MovieDNA],
) -> List[Tuple[MovieDNA, int, int, str]]:
    exact_matches = []
    for movie in movies:
        for candidate in (movie.title, movie.original_title or ""):
            normalized_title = _normalize_text(candidate)
            exact_matches.extend(
                (movie, start, end, len(normalized_title), normalized_title)
                for start, end in _term_spans(normalized_query, candidate)
            )

    title_matches = []
    for movie, start, end, length, normalized_title in exact_matches:
        is_part_of_longer_title = any(
            other_start <= start
            and end <= other_end
            and other_length > length
            for _other_movie, other_start, other_end, other_length, _term in exact_matches
        )
        if not is_part_of_longer_title:
            title_matches.append((movie, start, end, normalized_title))

    base_matches: Dict[str, List[MovieDNA]] = {}
    for movie in movies:
        base = _title_base(movie.title)
        normalized_base = _normalize_text(base)
        if base != movie.title and len(normalized_base) >= 4:
            base_matches.setdefault(normalized_base, []).append(movie)

    for base, candidates in base_matches.items():
        if len(candidates) != 1:
            continue
        for start, end in _term_spans(normalized_query, base):
            # A four-digit title prefix is otherwise indistinguishable
            # from a release year. Keep it for standalone or explicit
            # comparisons, not as an incidental reference in prose.
            if (
                re.fullmatch(r"\d{4}", base)
                and normalized_query != base
                and start != _reference_cue_end(normalized_query)
            ):
                continue
            if any(
                exact_start <= start and end <= exact_end
                for _movie, exact_start, exact_end, _term in title_matches
            ):
                continue
            title_matches.append((candidates[0], start, end, base))

    return title_matches


def _find_excluded_movies(query: str, movies: List[MovieDNA]) -> List[MovieDNA]:
    normalized_query = _normalize_text(query)
    excluded = []
    seen = set()
    for movie, _start, _end, matched_title in sorted(
        _find_title_matches(normalized_query, movies),
        key=lambda match: match[1],
    ):
        identity = (movie.title.casefold(), movie.year)
        if _is_negated(normalized_query, matched_title) and identity not in seen:
            excluded.append(movie)
            seen.add(identity)
    return excluded


def _full_title_aliases(movie: MovieDNA) -> set[str]:
    return {
        normalized
        for title in (movie.title, movie.original_title or "")
        if (normalized := _normalize_text(title))
    }


def _find_reference_movies(
    query: str, movies: List[MovieDNA], reference_movie: MovieDNA | None = None,
) -> List[MovieDNA]:
    normalized_query = _normalize_text(query)
    reference_start = 0
    if _TOPIC_REQUEST.match(normalized_query):
        cue_end = _reference_cue_end(normalized_query)
        if cue_end is None:
            return []
        # Before the comparison cue, a matching word is part of the topic.
        reference_start = cue_end
    excluded_identities = {
        (movie.title.casefold(), movie.year)
        for movie in _find_excluded_movies(normalized_query, movies)
    }
    selected_aliases = _full_title_aliases(reference_movie) if reference_movie else set()
    reference_matches = [
        match
        for match in _find_title_matches(normalized_query, movies)
        if match[1] >= reference_start
        and (match[0].title.casefold(), match[0].year) not in excluded_identities
        # The selected release resolves shared title mentions, but a distinct
        # alias mentioned in the query may still refer to another release.
        and (match[3] not in selected_aliases or match[0] is reference_movie)
    ]

    if reference_matches:
        ordered_references = []
        seen = set()
        for movie, start, _end, _term in reference_matches:
            identity = (movie.title.casefold(), movie.year)
            if identity not in seen:
                ordered_references.append((start, movie))
                seen.add(identity)

        exact_spans = [(start, end) for _movie, start, end, _term in reference_matches]
        for hint, start in _reference_list_hints(normalized_query):
            if len(hint) < 4 or any(
                exact_start <= start < exact_end
                for exact_start, exact_end in exact_spans
            ):
                continue
            movie = _fuzzy_reference_match(
                hint,
                movies,
                excluded_identities | seen,
            )
            if movie is None:
                continue
            identity = (movie.title.casefold(), movie.year)
            ordered_references.append((start, movie))
            seen.add(identity)

        return [movie for _start, movie in sorted(ordered_references, key=lambda item: item[0])]

    hint = _reference_hint(normalized_query)
    if len(hint) < 4:
        return []

    fuzzy_match = _fuzzy_reference_match(hint, movies, excluded_identities)
    return [fuzzy_match] if fuzzy_match is not None else []


def _without_reference_titles(
    query: str,
    references: List[MovieDNA],
) -> str:
    trait_query = query
    hint = _reference_hint(query)
    if references and hint:
        trait_query = trait_query.replace(hint, " ", 1)
    for movie in references:
        candidates = {
            _normalize_text(candidate)
            for candidate in (
                movie.title,
                movie.original_title or "",
                _title_base(movie.title),
            )
            if candidate
        }
        for candidate in sorted(candidates, key=len, reverse=True):
            pattern = rf"\b{re.escape(candidate)}\b"
            trait_query, replacements = re.subn(
                pattern,
                " ",
                trait_query,
                count=1,
            )
            if replacements:
                break

    return " ".join(trait_query.split())


def is_reference_recommendation(query: str, movies: List[MovieDNA]) -> bool:
    """Return whether an auto-mode query asks for a variation on a movie."""
    normalized_query = _normalize_text(query)
    references = _find_reference_movies(normalized_query, movies)
    if not references:
        return False
    if _reference_hint(normalized_query):
        return True

    trait_query = _without_reference_titles(normalized_query, references)
    return any(
        _contains_term(trait_query, term)
        for term in REFERENCE_MODIFIER_TERMS
    )


def _apply_modifier(query: str, keyword: str, current: int) -> int:
    escaped = re.escape(_normalize_text(keyword))
    less_patterns = (
        rf"less\s+{escaped}",
        rf"not\s+(?:too\s+)?{escaped}",
        rf"without\s+(?:too\s+much\s+)?{escaped}",
    )
    more_patterns = (
        rf"more\s+{escaped}",
        rf"very\s+{escaped}",
        rf"really\s+{escaped}",
    )

    if any(re.search(pattern, query) for pattern in less_patterns):
        return max(5, current - 25)
    if any(re.search(pattern, query) for pattern in more_patterns):
        return min(100, max(INTENSIFIED_TRAIT_TARGET, current + 20))
    return max(POSITIVE_TRAIT_TARGET, current)


def _soft_preference_target(query: str, term: str) -> int | None:
    escaped = re.escape(_normalize_text(term)).replace(r"\ ", r"\s+")
    moderate_pattern = (
        rf"\b(?:not\s+(?:too(?:\s+much)?|very)|"
        rf"without\s+too\s+much)\s+{escaped}\b"
    )
    everyday_moderate_pattern = (
        rf"\b(?:nothing|(?:is|are|was|were)n\s*t|"
        rf"{_DISLIKE_PREFIX}\s+(?:anything|something))\s+"
        r"(?:too(?:\s+much)?|very|overly|super|really|that)\s+"
        rf"(?:\w+\s+(?:or|and)\s+(?:too\s+)?)?{escaped}\b"
    )
    if re.search(moderate_pattern, query) or re.search(
        everyday_moderate_pattern, query
    ):
        return 40
    low_prefix = "|".join(
        re.escape(prefix).replace(r"\ ", r"\s+")
        for prefix in LOW_PREFERENCE_PREFIXES
    )
    # The article changes the meaning: "little humor" and "few laughs" ask
    # for low amounts, while "a little humor" and "a few laughs" ask for
    # mild amounts. Keep the bare quantifiers out of LOW_PREFERENCE_PREFIXES
    # so their matches cannot consume the established mild phrases below.
    bare_little_pattern = rf"(?<!\ba )\blittle\s+{escaped}\b"
    bare_few_pattern = rf"(?<!\ba )\bfew\s+{escaped}\b"
    if (
        re.search(rf"\b(?:{low_prefix})\s+{escaped}\b", query)
        or re.search(bare_little_pattern, query)
        or re.search(bare_few_pattern, query)
    ):
        return 30
    mild_prefix = "|".join(
        re.escape(prefix).replace(r"\ ", r"\s+")
        for prefix in MILD_PREFIXES
    )
    if re.search(rf"\b(?:{mild_prefix})\s+{escaped}\b", query):
        return 60
    return None


@lru_cache(maxsize=1)
def _preference_list_terms() -> Tuple[str, ...]:
    raw_terms = set(THEME_VOCAB) | set(THEME_ALIASES) | set(LANGUAGE_WORDS)
    raw_terms.update(
        term
        for aliases in THEME_ALIASES.values()
        for term in aliases
    )
    raw_terms.update(
        term
        for aliases in COUNTRY_ALIASES.values()
        for term in aliases
    )
    raw_terms.update(
        term
        for keywords in DIMENSION_RULES.values()
        for term in keywords
    )
    normalized_terms = {_normalize_text(term) for term in raw_terms}
    return tuple(sorted(
        (term for term in normalized_terms if term),
        key=lambda term: (len(term.split()), len(term)),
        reverse=True,
    ))


def _is_preference_list_prefix(prefix: str) -> bool:
    """Recognize earlier items in a punctuation-stripped preference list."""
    remaining = prefix.strip()
    if not remaining:
        return False

    filler = re.compile(
        r"^(?:a|an|any|and|or|nor|movie|movies|film|films|"
        r"title|titles|genre|genres)\b\s*"
    )
    while remaining:
        filler_match = filler.match(remaining)
        if filler_match:
            remaining = remaining[filler_match.end():].strip()
            continue

        matched = next(
            (
                term
                for term in _preference_list_terms()
                if remaining == term or remaining.startswith(f"{term} ")
            ),
            None,
        )
        if matched is None:
            return False
        remaining = remaining[len(matched):].strip()

    return True


def _continues_dislike(prefix: str, suffix: str) -> bool:
    """Tell "nothing scary or violent" from "nothing scary, funny please".

    Commas are gone by now, so a later item only shares the dislike when a
    conjunction ties it to the list.
    """
    if not _is_preference_list_prefix(prefix):
        return False
    if re.search(r"\b(?:or|nor)\b", prefix) or re.match(r"\s+(?:or|nor)\b", suffix):
        return True
    pair = re.fullmatch(r"(.+?)(?:\s+(?:movies?|films?))?\s+and(?:\s+(?:a|an|any))?", prefix)
    return bool(pair) and pair.group(1) in _preference_list_terms()


def _is_negated(query: str, term: str) -> bool:
    if _soft_preference_target(query, term) is not None:
        return False
    normalized_term = _normalize_text(term)
    if (
        normalized_term in COMPACT_NEGATED_TERMS
        and _contains_term(query, normalized_term)
    ):
        return True
    escaped = re.escape(normalized_term).replace(r"\ ", r"\s+")
    if re.search(rf"\b{escaped}\s+free\b", query):
        return True
    pattern = (
        rf"\b(?:{DIRECT_NEGATION_PREFIX}|{NEGATION_PREFIX})\s+"
        rf"(?:{_NEGATED_QUANTIFIER}\s+)?{escaped}\b"
    )
    if re.search(pattern, query):
        return True

    # Carry a negation across short, coordinated lists such as
    # "no horror or thriller" without crossing a contrasting clause.
    for negation in re.finditer(rf"\b{NEGATION_PREFIX}\b", query):
        clause = re.split(
            r"\b(?:but|instead|although|though|yet|with)\b",
            query[negation.end():],
            maxsplit=1,
        )[0]
        term_match = re.search(rf"\b{escaped}\b", clause)
        if term_match is None:
            continue

        prefix = term_match.string[:term_match.start()].strip()
        prefix = re.sub(r"^(?:a|an|any|too\s+much)\s+", "", prefix)
        suffix = term_match.string[term_match.end():]
        if (
            len(prefix.split()) <= 8
            and (
                re.search(r"\b(?:and|or|nor)\s*$", prefix)
                or re.search(r"\b(?:and|or|nor)\b", suffix)
                or _is_preference_list_prefix(prefix)
            )
        ):
            return True

    for negation in re.finditer(rf"\b{DIRECT_NEGATION_PREFIX}\b", query):
        # "I hate horror and love comedy" turns positive at the second verb.
        clause = re.split(
            r"\band\s+(?:i\s+)?(?:love|like|want|prefer)\s+\w",
            query[negation.end():],
            maxsplit=1,
        )[0]
        for term_match in re.finditer(rf"\b{escaped}\b", clause):
            prefix = re.sub(
                rf"^{_NEGATED_QUANTIFIER}\s+",
                "",
                clause[:term_match.start()].strip(),
            )
            if _continues_dislike(prefix, clause[term_match.end():]):
                return True

    return False


def excluded_indian_languages(query: str) -> list[str]:
    """Separate original-language exclusions from country preferences."""
    text = _normalize_text(query)
    return list(dict.fromkeys(
        code
        for word, codes in LANGUAGE_WORDS.items()
        if _contains_term(text, word) and _is_negated(text, word)
        for code in codes
        if code in INDIAN_LANGUAGES
    ))


def _is_reduced(query: str, term: str) -> bool:
    escaped = re.escape(_normalize_text(term)).replace(r"\ ", r"\s+")
    return bool(re.search(rf"\bless\s+{escaped}\b", query))


def _is_increased(query: str, term: str) -> bool:
    escaped = re.escape(_normalize_text(term)).replace(r"\ ", r"\s+")
    return bool(re.search(rf"\bmore\s+{escaped}\b", query))


def _limited_trait_target(
    query: str,
    terms: Tuple[str, ...],
) -> int | None:
    """Return the requested DNA intensity for a separate trait limit."""
    for term in terms:
        if not _contains_term(query, term):
            continue
        soft_target = _soft_preference_target(query, term)
        if soft_target is not None:
            return soft_target
        if _is_negated(query, term):
            return 10
        if _is_reduced(query, term):
            return 50
    return None


def _limited_violence_target(query: str) -> int | None:
    """Return the requested action intensity for a violence limitation."""
    return _limited_trait_target(query, VIOLENCE_TERMS)


def _requests_genre(query: str, genre: str) -> bool:
    """Return whether a canonical genre is requested without a modifier."""
    return (
        _contains_term(query, genre)
        and not _is_negated(query, genre)
        and not _is_reduced(query, genre)
        and _soft_preference_target(query, genre) is None
    )


def _requests_action_genre(query: str) -> bool:
    """Distinguish action as a genre from violence as an intensity limit."""
    if (
        not _contains_term(query, "action")
        or _is_reduced(query, "action")
        or _soft_preference_target(query, "action") is not None
    ):
        return False
    if not _is_negated(query, "action"):
        return True
    # Punctuation normalization turns "non-violent action" into this form.
    # The negation qualifies violent, rather than the following genre noun.
    return bool(re.search(r"\bnon\s*violent\s+action\b", query))


def _relative_reference_target(
    query: str,
    term: str,
    dimension: str,
    baseline: int,
) -> int | None:
    """Apply explicit more/less modifiers relative to a reference profile."""
    if not (_is_increased(query, term) or _is_reduced(query, term)):
        return None

    direction = -1 if (
        dimension == "darkness" and term in LIGHT_TONE_TERMS
        or dimension == "pacing" and term in SLOW_PACING_TERMS
    ) else 1
    if _is_reduced(query, term):
        direction *= -1
    return max(0, min(100, baseline + direction * 25))


def _positive_dimension_term(query: str, terms: Tuple[str, ...]) -> str | None:
    """Prefer an explicit positive trait over a separate negated alias."""
    modified_spans = []
    for term in terms:
        if not (
            _is_negated(query, term)
            or _is_reduced(query, term)
            or _soft_preference_target(query, term) is not None
        ):
            continue
        escaped = re.escape(_normalize_text(term)).replace(r"\ ", r"\s+")
        modified_spans.extend(
            match.span()
            for match in re.finditer(rf"\b{escaped}\b", query)
        )

    matches = []
    for term in terms:
        if (
            _is_negated(query, term)
            or _is_reduced(query, term)
            or _soft_preference_target(query, term) is not None
        ):
            continue
        normalized_term = _normalize_text(term)
        escaped = re.escape(normalized_term).replace(r"\ ", r"\s+")
        for match in re.finditer(rf"\b{escaped}\b", query):
            start, end = match.span()
            if any(
                modified_start <= start and end <= modified_end
                for modified_start, modified_end in modified_spans
            ):
                continue
            matches.append((start, -len(normalized_term), term))
            break

    return min(matches)[2] if matches else None


def _expand_abbreviated_year(anchor_year: int, value: str) -> int:
    """Expand a two-digit range endpoint to the nearest supported full year."""
    if len(value) == 4:
        return int(value)

    suffix = int(value)
    century = (anchor_year // 100) * 100
    candidates = (
        century - 100 + suffix,
        century + suffix,
        century + 100 + suffix,
    )
    supported = (year for year in candidates if 1900 <= year <= 2099)
    return min(supported, key=lambda year: (abs(year - anchor_year), year))


def _decade_bounds(query: str, match: re.Match, start_year: int) -> Tuple[int, int]:
    segment_match = re.search(
        r"\b(?:the\s+)?(early|mid|late)\s*$",
        query[:match.start()],
    )
    if segment_match is None:
        return start_year, start_year + 9

    start_offset, end_offset = DECADE_SEGMENTS[segment_match.group(1)]
    return start_year + start_offset, start_year + end_offset


def _extract_decade_bounds(query: str) -> Tuple[int, int] | None:
    decade_match = re.search(r"\b((?:19|20)\d{2})\s*s\b", query)
    if decade_match:
        return _decade_bounds(query, decade_match, int(decade_match.group(1)))

    modern_short_decade_match = re.search(
        r"(?<!\w)(?:the\s+)?([01]0)\s*s\b",
        query,
    )
    if modern_short_decade_match:
        return _decade_bounds(
            query,
            modern_short_decade_match,
            2000 + int(modern_short_decade_match.group(1)),
        )

    short_decade_match = re.search(
        r"(?<!\w)(?:the\s+)?([3-9]\d)\s*s\b",
        query,
    )
    if short_decade_match:
        return _decade_bounds(
            query,
            short_decade_match,
            1900 + int(short_decade_match.group(1)),
        )

    for word, start_year in DECADE_WORDS.items():
        word_match = re.search(rf"\b{word}\b", query)
        if word_match:
            return _decade_bounds(query, word_match, start_year)

    return None


def _extract_century_reference(
    query: str,
) -> Tuple[re.Match[str], int, int] | None:
    century_match = re.search(
        r"\b(19th|20th|21st|nineteenth|twentieth|twenty\s+first)\s+century\b",
        query,
    )
    if century_match is None:
        return None
    century_min, century_max = CENTURY_BOUNDS[century_match.group(1)]
    return century_match, century_min, century_max


def _matching_years(query: str, patterns: Tuple[str, ...]) -> List[int]:
    return [
        int(match.group(1))
        for pattern in patterns
        for match in re.finditer(pattern, query)
    ]


def _relative_age_value(value: str) -> int:
    if value in {"couple", "couple of", "a couple", "a couple of"}:
        return 2
    if value in {"few", "a few"}:
        return 3
    if value in {"half dozen", "half a dozen"}:
        return 6
    if value in {"dozen", "a dozen"}:
        return 12
    if value == "a":
        return 1
    if value.isdigit():
        return int(value)
    return sum(_RELATIVE_AGE_WORD_VALUES[word] for word in value.split())


def _requests_recent_releases(query: str) -> bool:
    return any(
        not _recent_release_match_is_negated(query, match)
        for pattern in _RECENT_RELEASE_PATTERNS
        for match in re.finditer(pattern, query)
    )


def _recent_release_match_is_negated(query: str, match: re.Match[str]) -> bool:
    prefix = query[:match.start()].rstrip()
    return bool(re.search(
        rf"\b{NEGATION_PREFIX}(?:\s+(?:a|an|any|the))?$",
        prefix,
    ))


def _requests_non_recent_releases(query: str) -> bool:
    if any(
        _recent_release_match_is_negated(query, match)
        for pattern in _RECENT_RELEASE_PATTERNS
        for match in re.finditer(pattern, query)
    ):
        return True

    return bool(re.search(
        r"\b(?:movies?|films?)\s+"
        r"(?:(?:that|which)\s+)?"
        r"(?:(?:(?:are|were)\s+)?not|aren\s+t|weren\s+t)\s+"
        r"(?:recent|new|(?:recently|newly|just)\s+released|"
        r"(?:released|made)\s+(?:recently|lately|just\s+now))\b",
        query,
    ))


def _normalize_negated_boundaries(query: str) -> str:
    """Rewrite "nothing older than 2000" as the supported "not older than 2000"."""
    def rewrite(match: re.Match[str]) -> str:
        boundary = " ".join(match.group("boundary").split())
        if boundary in {"earlier than", "later than"}:
            return f"no {boundary}"
        if boundary in {"pre", "prior to"}:
            return "not before"
        if boundary in {"post", "subsequent to"}:
            return "not after"
        return f"not {boundary}"

    return re.sub(
        rf"\b(?:{DIRECT_NEGATION_PREFIX}|no)"
        r"(?:\s+(?:anything|something|any|a))?"
        r"(?:\s+(?:movies?|films?))?"
        r"(?:\s+(?:from|made|released|produced))?\s+"
        rf"(?P<boundary>{_STRICT_MIN_BOUNDARY_TERM_PATTERN}|"
        rf"{_STRICT_MAX_BOUNDARY_TERM_PATTERN})\b",
        rewrite,
        query,
    )


def _extract_year_range(query: str) -> Tuple[int | None, int | None]:
    query = _normalize_negated_boundaries(query)
    min_year = None
    max_year = None

    current_year = date.today().year
    current_decade_patterns = (
        r"\b(?:from|in|during|over|within|of)\s+(?:the\s+)?"
        r"(?:this|current)\s+decade\b",
        r"\b(?:movies?|films?)\s+"
        r"(?:(?:from|in|during|over|within|of)\s+)?(?:the\s+)?"
        r"(?:this|current)\s+decade\b",
        r"\b(?:this|current)\s+decade\s+(?:movies?|films?)\b",
    )
    current_decade_match = any(
        re.search(pattern, query) is not None
        for pattern in current_decade_patterns
    )
    rolling_year_patterns = (
        r"\b(?:from|in|during|over|within|of)\s+(?:the\s+)?"
        rf"(?P<window_kind>{_ROLLING_WINDOW_KIND_PATTERN})\s+"
        rf"(?:(?P<year_count>{_RELATIVE_AGE_PATTERN})\s+{_RELATIVE_YEAR_UNIT_PATTERN}|"
        r"(?P<decade>decade)|(?P<single_year>year))\b",
        r"\b(?:movies?|films?)\s+"
        r"(?:(?:released|made|produced)\s+)?(?:from\s+)?(?:the\s+)?"
        rf"(?P<window_kind>{_ROLLING_WINDOW_KIND_PATTERN})\s+"
        rf"(?:(?P<year_count>{_RELATIVE_AGE_PATTERN})\s+{_RELATIVE_YEAR_UNIT_PATTERN}|"
        r"(?P<decade>decade)|(?P<single_year>year))\b",
        rf"\b(?P<window_kind>{_ROLLING_WINDOW_KIND_PATTERN})\s+"
        rf"(?:(?P<year_count>{_RELATIVE_AGE_PATTERN})\s+{_RELATIVE_YEAR_UNIT_PATTERN}|"
        r"(?P<decade>decade)|(?P<single_year>year))\s+(?:movies?|films?)\b",
    )
    rolling_year_match = next(
        (
            match
            for pattern in rolling_year_patterns
            if (match := re.search(pattern, query)) is not None
        ),
        None,
    )
    if (
        rolling_year_match
        and rolling_year_match.group("single_year")
        and rolling_year_match.group("window_kind") in {"last", "previous", "prior"}
    ):
        # The calendar-year branch below also understands open-ended phrases
        # such as "last year or later". Do not let the rolling parser consume
        # those qualifiers just because the count is omitted.
        rolling_year_match = None
    if current_decade_match:
        min_year = current_year // 10 * 10
        max_year = current_year
    elif rolling_year_match:
        window_kind = rolling_year_match.group("window_kind")
        if rolling_year_match.group("year_count"):
            year_count = _relative_age_value(
                rolling_year_match.group("year_count")
            )
        else:
            year_count = 10 if rolling_year_match.group("decade") else 1
        if (
            window_kind in {"previous", "prior"}
            and rolling_year_match.group("decade")
        ):
            min_year = (current_year // 10 - 1) * 10
            max_year = min_year + 9
        elif window_kind in {"previous", "prior"}:
            min_year = current_year - year_count
            max_year = current_year - 1
        else:
            min_year = current_year - year_count + 1
            max_year = current_year
    else:
        relative_year_match = re.search(
            r"\b(?:(this|current)|(last|previous|prior))\s+year\b",
            query,
        )
        if relative_year_match:
            prefix = query[:relative_year_match.start()].rstrip()
            suffix = query[relative_year_match.end():].lstrip()
            year = current_year if relative_year_match.group(1) else current_year - 1
            if re.search(
                r"\b(?:since|on\s+or\s+after|"
                r"not\s+(?:(?:released|made|produced)\s+)?before|"
                r"no\s+earlier\s+than|at\s+least|"
                r"(?:no|not)\s+older\s+than)(?:\s+the)?\s*$",
                prefix,
            ) or re.match(
                r"^(?:(?:or|and)\s+)?(?:later|newer|onwards?)\b",
                suffix,
            ):
                min_year = year
            elif re.search(
                r"\b(?:through|until|up\s+to|on\s+or\s+before|"
                r"not\s+(?:(?:released|made|produced)\s+)?after|"
                r"no\s+later\s+than|at\s+most|"
                r"(?:no|not)\s+newer\s+than)(?:\s+the)?\s*$",
                prefix,
            ) or re.match(
                r"^(?:(?:or|and)\s+)?(?:earlier|older)\b",
                suffix,
            ):
                max_year = year
            elif re.search(r"\b(?:after|newer\s+than)(?:\s+the)?\s*$", prefix):
                min_year = year + 1
            elif re.search(r"\b(?:before|older\s+than)(?:\s+the)?\s*$", prefix):
                max_year = year - 1
            elif not re.search(r"\b(?:and|to)(?:\s+the)?\s*$", prefix):
                min_year = year
                max_year = year

    exact_release_age = re.search(
        r"\b(?:"
        r"(?:movies?|films?)\s+(?:(?:that|which)\s+are\s+)?(?:exactly\s+)?"
        rf"(?P<old>{_RELATIVE_AGE_PATTERN})\s+{_RELATIVE_YEAR_UNIT_PATTERN}\s+old"
        r"(?!\s+(?:or|and)\s+(?:older|newer|younger)\b)|"
        rf"(?P<suffix_old>{_RELATIVE_AGE_PATTERN})\s+{_RELATIVE_YEAR_UNIT_PATTERN}\s+old\s+"
        r"(?:movies?|films?)|"
        r"(?:from|released|made|produced|came\s+out)\s+"
        rf"(?P<ago>{_RELATIVE_AGE_PATTERN})\s+{_RELATIVE_YEAR_UNIT_PATTERN}\s+(?:ago|back)"
        r")\b",
        query,
    )
    if exact_release_age:
        age = (
            exact_release_age.group("old")
            or exact_release_age.group("suffix_old")
            or exact_release_age.group("ago")
        )
        min_year = max_year = current_year - _relative_age_value(age)

    release_age = re.search(
        r"\b(?:"
        r"(?P<bound>at\s+least|at\s+most|(?:no|not)\s+more\s+than|"
        r"(?:no|not)\s+(?:older|newer|younger)\s+than|"
        r"(?:no|not)\s+less\s+than|up\s+to)\s+"
        rf"(?P<prefix_age>{_RELATIVE_AGE_PATTERN})\s+{_RELATIVE_YEAR_UNIT_PATTERN}(?:\s+old)?|"
        rf"(?P<suffix_age>{_RELATIVE_AGE_PATTERN})\s+{_RELATIVE_YEAR_UNIT_PATTERN}\s+old\s+"
        r"(?:or|and)\s+(?P<direction>older|newer|younger)"
        r")\b",
        query,
    )
    if release_age:
        age = release_age.group("prefix_age") or release_age.group("suffix_age")
        cutoff_year = current_year - _relative_age_value(age)
        is_minimum_age = (
            release_age.group("bound") in {
                "at least",
                "no newer than",
                "not newer than",
                "no younger than",
                "not younger than",
                "no less than",
                "not less than",
            }
            or release_age.group("direction") == "older"
        )
        if is_minimum_age:
            max_year = min(max_year if max_year is not None else cutoff_year, cutoff_year)
        else:
            min_year = max(min_year or cutoff_year, cutoff_year)

    strict_release_age = re.search(
        r"(?<!no )(?<!not )\b"
        r"(?P<direction>younger\s+than|newer\s+than|less\s+than|under|"
        r"older\s+than|more\s+than|over)\s+"
        rf"(?P<age>{_RELATIVE_AGE_PATTERN})\s+{_RELATIVE_YEAR_UNIT_PATTERN}(?:\s+old)?\b",
        query,
    )
    if strict_release_age:
        cutoff_year = current_year - _relative_age_value(
            strict_release_age.group("age")
        )
        if strict_release_age.group("direction") in {
            "younger than",
            "newer than",
            "less than",
            "under",
        }:
            min_year = max(min_year or cutoff_year + 1, cutoff_year + 1)
        else:
            max_year = min(
                max_year if max_year is not None else cutoff_year - 1,
                cutoff_year - 1,
            )

    range_patterns = (
        r"\b(?:from|in|during)\s+(?:both\s+)?"
        r"((?:19|20)\d{2})\s+(?:and|or)\s+"
        r"((?:19|20)\d{2})\b",
        r"\b(?:both\s+)?((?:19|20)\d{2})\s+(?:and|or)\s+"
        r"((?:19|20)\d{2})\s+(?:movies?|films?)\b",
        r"\bbetween\s+(?:(?:the\s+)?year\s+)?"
        r"((?:19|20)\d{2})\s+(?:and\s+|to\s+)?"
        r"(?:(?:the\s+)?year\s+)?"
        r"((?:19|20)\d{2}|\d{2})\b",
        r"\b(?:(?:movies?|films?)\s+)?(?:released\s+)?from\s+"
        r"(?:(?:the\s+)?year\s+)?"
        r"((?:19|20)\d{2})\s+(?:(?:to|through|until)\s+)?"
        r"(?:(?:the\s+)?year\s+)?"
        r"((?:19|20)\d{2}|\d{2})\b",
        r"\b(?:movies?|films?)\s+(?:released\s+)?"
        r"(?:(?:the\s+)?year\s+)?"
        r"((?:19|20)\d{2})\s+(?:(?:to|through|until)\s+)?"
        r"(?:(?:the\s+)?year\s+)?"
        r"((?:19|20)\d{2}|\d{2})\b",
        r"\b(?:released\s+)?(?:(?:the\s+)?year\s+)?"
        r"((?:19|20)\d{2})\s+(?:(?:to|through|until)\s+)?"
        r"(?:(?:the\s+)?year\s+)?"
        r"((?:19|20)\d{2}|\d{2})\s+(?:movies?|films?)\b",
    )
    range_match = next(
        (
            match
            for pattern in range_patterns
            if (match := re.search(pattern, query)) is not None
        ),
        None,
    )
    if range_match:
        first_year = int(range_match.group(1))
        second_year = _expand_abbreviated_year(first_year, range_match.group(2))
        # Coordinated years describe two exact releases, whereas the other
        # forms above describe a continuous range. CineDNA's intent model can
        # represent the former without adding unintended years only when the
        # requested years are adjacent.
        coordinated_years = bool(re.search(
            r"\b(?:and|or)\b",
            range_match.group(0),
        ) and not re.search(r"\bbetween\b", range_match.group(0)))
        if not coordinated_years or abs(first_year - second_year) == 1:
            min_year = min(first_year, second_year)
            max_year = max(first_year, second_year)

    previous_year_range = re.search(
        r"\b(?:between\s+(?:(?:the\s+)?year\s+)?(?P<between>(?:19|20)\d{2})\s+and|"
        r"from\s+(?:(?:the\s+)?year\s+)?(?P<from>(?:19|20)\d{2})\s+(?:to|through|until))"
        r"\s+(?:the\s+)?(?:last|previous)\s+year\b",
        query,
    )
    if previous_year_range:
        first_year = int(
            previous_year_range.group("between") or previous_year_range.group("from")
        )
        min_year, max_year = sorted((first_year, current_year - 1))

    inclusive_min_patterns = (
        r"\b(?:from\s+)?((?:19|20)\d{2})\s+"
        rf"(?:(?:or|and)\s+)?(?:{_INCLUSIVE_MIN_SUFFIX_TERM_PATTERN})\b",
        r"\b(?:from\s+)?((?:19|20)\d{2})\s+"
        r"(?:(?:to|through|until)\s+)?(?:the\s+)?"
        r"(?:present|now|today|current|date|this(?:\s+year)?)\b",
        r"\bbetween\s+((?:19|20)\d{2})\s+and\s+"
        r"(?:the\s+)?(?:present|now|today|date|current(?:\s+year)?|"
        r"this(?:\s+year)?)\b",
        r"\b(?:not\s+(?:(?:released|made|produced)\s+)?before|no\s+earlier\s+than|"
        r"on\s+or\s+after|at\s+least|"
        r"(?:no|not)\s+older\s+than)\s+"
        r"(?:(?:the\s+)?year\s+)?"
        r"((?:19|20)\d{2})\b",
    )
    inclusive_min_years = _matching_years(query, inclusive_min_patterns)
    if inclusive_min_years:
        min_year = max(min_year or 0, *inclusive_min_years)

    inclusive_max_suffix_pattern = (
        rf"\b((?:19|20)\d{{2}})\s+(?:or|and)\s+"
        rf"(?:{_INCLUSIVE_MAX_SUFFIX_TERM_PATTERN})\b"
    )
    inclusive_max_patterns = (
        inclusive_max_suffix_pattern,
        r"\b(?:not\s+(?:(?:released|made|produced)\s+)?after|no\s+later\s+than|"
        r"on\s+or\s+before|at\s+most|"
        r"(?:no|not)\s+newer\s+than)\s+"
        r"(?:(?:the\s+)?year\s+)?"
        r"((?:19|20)\d{2})\b",
    )
    if not range_match:
        inclusive_max_patterns += (
            r"\b(?:up\s+to|through|until)\s+"
            r"(?:(?:the\s+)?year\s+)?((?:19|20)\d{2})\b",
        )
    inclusive_max_years = _matching_years(query, inclusive_max_patterns)
    inclusive_max_suffix_years = _matching_years(
        query,
        (inclusive_max_suffix_pattern,),
    )
    if inclusive_max_years:
        strictest_max = min(inclusive_max_years)
        max_year = min(
            max_year if max_year is not None else strictest_max,
            strictest_max,
        )

    after_pattern = (
        r"(?<!not )(?<!no )(?<!or )(?<!not released )(?<!not made )"
        r"(?<!not produced )"
        rf"\b(?:{_STRICT_MIN_BOUNDARY_TERM_PATTERN})\s+"
        r"(?:(?:the\s+)?year\s+)?"
        r"((?:19|20)\d{2})\b"
    )
    after_years = [
        int(match.group(1)) + 1
        for match in re.finditer(after_pattern, query)
    ]
    if after_years:
        min_year = max(min_year or 0, *after_years)

    since_years = _matching_years(
        query,
        (
            r"\bsince\s+(?:(?:the\s+)?year\s+)?"
            r"((?:19|20)\d{2})\b",
        ),
    )
    if since_years:
        min_year = max(min_year or 0, *since_years)

    before_pattern = (
        r"(?<!not )(?<!no )(?<!or )(?<!not released )(?<!not made )"
        r"(?<!not produced )"
        rf"\b(?:{_STRICT_MAX_BOUNDARY_TERM_PATTERN})\s+"
        r"(?:(?:the\s+)?year\s+)?"
        r"((?:19|20)\d{2})\b"
    )
    before_years = [
        int(match.group(1)) - 1
        for match in re.finditer(before_pattern, query)
    ]
    if before_years:
        strictest_before = min(before_years)
        max_year = min(max_year or strictest_before, strictest_before)

    if min_year is None and max_year is not None:
        from_years = _matching_years(
            query,
            (
                r"\bfrom\s+(?:(?:the\s+)?year\s+)?"
                r"((?:19|20)\d{2})\b",
            ),
        )
        if from_years and not set(from_years) & set(inclusive_max_suffix_years):
            min_year = max(from_years)

    exact_patterns = (
        r"\b(?:something|anything|one)\s+"
        r"(?:(?:from|in|during)\s+|(?:from\s+)?back\s+in\s+)"
        r"(?:(?:the\s+)?year\s+)?((?:19|20)\d{2})\b",
        r"\b(?:movies?|films?|releases?|titles?)\s+"
        r"(?:(?:released|made|produced)\s+)?"
        r"(?:(?:from|in|during|of)\s+|(?:from\s+)?back\s+in\s+)?"
        r"(?:(?:the\s+)?year\s+)?"
        r"((?:19|20)\d{2})\b",
        r"\b(?:released|made|produced)\s+"
        r"(?:(?:in|during)\s+|back\s+in\s+)?"
        r"(?:(?:the\s+)?year\s+)?"
        r"((?:19|20)\d{2})\b",
        r"\bcame\s+out\s+(?:(?:in|during)\s+|back\s+in\s+)?"
        r"(?:(?:the\s+)?year\s+)?((?:19|20)\d{2})\b",
        r"\b((?:19|20)\d{2})\s+(?:movies?|films?|releases?|titles?)\b",
    )
    if min_year is None and max_year is None:
        exact_match = next(
            (
                match
                for pattern in exact_patterns
                if (match := re.search(pattern, query)) is not None
            ),
            None,
        )
        if exact_match:
            year = int(exact_match.group(1))
            min_year = max_year = year

    # Apostrophes normalize to spaces, so accept both "1990s" and the
    # common (though nonstandard) spellings "1990's" and "1990’s".
    decade_reference = re.search(rf"\b{_DECADE_REFERENCE_PATTERN}\b", query)
    decade_bounds = _extract_decade_bounds(query)
    if decade_bounds:
        decade_min, decade_max = decade_bounds
        prefix = query[:decade_reference.start()].rstrip()
        suffix = query[decade_reference.end():].lstrip()
        inclusive_min = bool(re.search(
            r"\b(?:since|on\s+or\s+after|no\s+earlier\s+than|"
            r"not\s+before)(?:\s+the)?\s*$",
            prefix,
        ) or re.match(
            r"^(?:(?:movies?|films?)\s+)?(?:(?:or|and)\s+)?"
            rf"(?:{_INCLUSIVE_MIN_SUFFIX_TERM_PATTERN})\b"
            r"(?!\s+(?:(?:the\s+)?year\s+)?(?:19|20)\d{2}\b)",
            suffix,
        ))
        inclusive_max = bool(re.search(
            r"\b(?:through|until|up\s+to|on\s+or\s+before|"
            r"no\s+later\s+than|not\s+after)(?:\s+the)?\s*$",
            prefix,
        ) or re.match(
            r"^(?:(?:movies?|films?)\s+)?(?:(?:or|and)\s+)?"
            rf"(?:{_INCLUSIVE_MAX_SUFFIX_TERM_PATTERN})\b"
            r"(?!\s+(?:(?:the\s+)?year\s+)?(?:19|20)\d{2}\b)",
            suffix,
        ))
        strict_min = re.search(
            rf"\b(?:{_STRICT_MIN_BOUNDARY_TERM_PATTERN})"
            r"(?:\s+the)?\s*$",
            prefix,
        )
        strict_max = re.search(
            rf"\b(?:{_STRICT_MAX_BOUNDARY_TERM_PATTERN})"
            r"(?:\s+the)?\s*$",
            prefix,
        )

        if inclusive_min:
            min_year = max(min_year or decade_min, decade_min)
        elif inclusive_max:
            max_year = min(max_year or decade_max, decade_max)
        elif strict_min:
            min_year = max(min_year or decade_max + 1, decade_max + 1)
        elif strict_max:
            max_year = min(max_year or decade_min - 1, decade_min - 1)
        else:
            min_year = max(min_year if min_year is not None else decade_min, decade_min)
            max_year = min(max_year if max_year is not None else decade_max, decade_max)

    century_reference = _extract_century_reference(query)
    if century_reference:
        century_match, century_min, century_max = century_reference
        prefix = query[:century_match.start()].rstrip()
        suffix = query[century_match.end():].lstrip()
        inclusive_min = bool(re.search(
            r"\b(?:since|on\s+or\s+after|no\s+earlier\s+than|"
            r"not\s+before)(?:\s+the)?\s*$",
            prefix,
        ) or re.match(
            r"^(?:(?:movies?|films?)\s+)?(?:(?:or|and)\s+)?"
            rf"(?:{_INCLUSIVE_MIN_SUFFIX_TERM_PATTERN})\b"
            r"(?!\s+(?:(?:the\s+)?year\s+)?(?:19|20)\d{2}\b)",
            suffix,
        ))
        inclusive_max = bool(re.search(
            r"\b(?:through|until|up\s+to|on\s+or\s+before|"
            r"no\s+later\s+than|not\s+after)(?:\s+the)?\s*$",
            prefix,
        ) or re.match(
            r"^(?:(?:movies?|films?)\s+)?(?:(?:or|and)\s+)?"
            rf"(?:{_INCLUSIVE_MAX_SUFFIX_TERM_PATTERN})\b"
            r"(?!\s+(?:(?:the\s+)?year\s+)?(?:19|20)\d{2}\b)",
            suffix,
        ))
        strict_min = re.search(
            rf"\b(?:{_STRICT_MIN_BOUNDARY_TERM_PATTERN})"
            r"(?:\s+the)?\s*$",
            prefix,
        )
        strict_max = re.search(
            rf"\b(?:{_STRICT_MAX_BOUNDARY_TERM_PATTERN})"
            r"(?:\s+the)?\s*$",
            prefix,
        )

        if inclusive_min:
            min_year = max(min_year or century_min, century_min)
        elif inclusive_max:
            max_year = min(max_year or century_max, century_max)
        elif strict_min:
            min_year = max(min_year or century_max + 1, century_max + 1)
        elif strict_max:
            max_year = min(max_year or century_min - 1, century_min - 1)
        else:
            min_year = max(
                min_year if min_year is not None else century_min,
                century_min,
            )
            max_year = min(
                max_year if max_year is not None else century_max,
                century_max,
            )

    return min_year, max_year


def parse_search_intent(
    query: str,
    movies: List[MovieDNA],
    reference_movie: MovieDNA | None = None,
) -> SearchIntent:
    raw_query = " ".join(query.split())
    lowered = _normalize_text(query)
    excluded_movies = _find_excluded_movies(lowered, movies)
    matched_references = _find_reference_movies(lowered, movies, reference_movie)
    references = []
    seen_references = set()
    for movie in (
        ([reference_movie] if reference_movie is not None else [])
        + matched_references
    ):
        identity = (movie.title.casefold(), movie.year)
        if identity not in seen_references:
            references.append(movie)
            seen_references.add(identity)
    trait_query = _without_reference_titles(lowered, references)

    if references:
        dimension_names = sorted({
            name
            for movie in references
            for name in movie.dimensions
        })
        target = {
            name: round(sum(values) / len(values))
            for name in dimension_names
            if (values := [
                movie.dimensions[name]
                for movie in references
                if name in movie.dimensions
            ])
        }
    else:
        target = {}
    reference_target = dict(target)

    include_themes: List[str] = []
    exclude_themes: List[str] = []
    preferred_countries: List[str] = []
    excluded_countries: List[str] = []
    excluded_languages = excluded_indian_languages(trait_query)
    languages = [
        code for code in requested_languages(trait_query)
        if code not in excluded_languages
    ]
    min_year, max_year = _extract_year_range(trait_query)
    prefer_recent = _requests_recent_releases(trait_query)
    prefer_non_recent = _requests_non_recent_releases(trait_query)
    current_year = date.today().year
    if prefer_recent:
        recent_min = current_year - 4
        min_year = max(min_year if min_year is not None else recent_min, recent_min)
        max_year = min(max_year if max_year is not None else current_year, current_year)
    elif prefer_non_recent:
        non_recent_max = current_year - 5
        max_year = min(
            max_year if max_year is not None else non_recent_max,
            non_recent_max,
        )

    for country, aliases in COUNTRY_ALIASES.items():
        matches = [
            alias for alias in aliases
            if _contains_term(trait_query, alias)
            # "Not Hindi" does not rule out every movie from India.
            and not (
                country == "India" and alias in LANGUAGE_WORDS
                and _is_negated(trait_query, alias)
            )
        ]
        matches.extend(
            _normalize_text(alias)
            for alias in CASE_SENSITIVE_COUNTRY_ALIASES.get(country, ())
            if re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", raw_query)
            and _contains_term(trait_query, alias)
        )
        if any(_is_negated(trait_query, alias) for alias in matches):
            excluded_countries.append(country)
        elif matches:
            preferred_countries.append(country)

    catalog_genres = {
        normalized
        for movie in movies
        for genre in movie.genres
        if (normalized := _normalize_text(genre)) and normalized != "movie"
    }
    catalog_themes = {
        normalized
        for movie in movies
        for theme in movie.themes
        if (normalized := _normalize_text(theme)) and normalized != "movie"
    }
    theme_aliases = {
        normalized
        for aliases in THEME_ALIASES.values()
        for alias in aliases
        if (normalized := _normalize_text(alias))
    }
    # Keep established aliases canonical. For example, a catalog entry can
    # carry the theme "violence", but queries for it intentionally map to the
    # broader action preference and DNA dimension.
    catalog_themes.difference_update(theme_aliases)
    has_family_audience_request = any(
        _contains_term(trait_query, term)
        for term in FAMILY_AUDIENCE_TERMS
    )
    for theme in THEME_VOCAB | catalog_genres | catalog_themes:
        # "For kids" describes the intended audience, not merely a story
        # about family. Avoid letting the shorter catalog theme consume the
        # more specific Family-genre preference.
        if theme == "family" and has_family_audience_request:
            continue
        if _contains_term(trait_query, theme) and _is_negated(
            trait_query, theme
        ):
            # A direct genre exclusion is stronger than a positive alias for
            # the same genre. For example, "scary but not horror" should
            # retain the dark tone signal without re-including Horror through
            # the earlier "scary" alias.
            exclude_themes.append(theme)
            continue
        plural_alias = _plural_theme_alias(theme)
        matched = _most_specific_term(
            trait_query,
            (
                theme,
                *THEME_ALIASES.get(theme, ()),
                *((plural_alias,) if plural_alias else ()),
            ),
        )
        if not matched:
            continue
        if _is_reduced(trait_query, matched):
            continue
        if _soft_preference_target(trait_query, matched) is not None:
            continue
        if _is_negated(trait_query, matched):
            exclude_themes.append(theme)
        else:
            include_themes.append(theme)

    for dimension, keywords in DIMENSION_RULES.items():
        matched = _most_specific_term(trait_query, keywords)
        if not matched:
            continue

        if (
            _is_negated(trait_query, matched)
            or _is_reduced(trait_query, matched)
            or _soft_preference_target(trait_query, matched) is not None
        ):
            matched = _positive_dimension_term(trait_query, keywords) or matched

        current = target.get(dimension, 75)
        soft_target = _soft_preference_target(trait_query, matched)
        negated = _is_negated(trait_query, matched)
        relative_target = (
            _relative_reference_target(
                trait_query,
                matched,
                dimension,
                reference_target[dimension],
            )
            if references and dimension in reference_target
            else None
        )
        if relative_target is not None:
            current = relative_target
        elif dimension == "pacing":
            negated_pacing = next(
                (
                    keyword
                    for keyword in keywords
                    if _contains_term(trait_query, keyword)
                    and _is_negated(trait_query, keyword)
                ),
                None,
            )
            reduced_pacing = next(
                (
                    keyword
                    for keyword in keywords
                    if _contains_term(trait_query, keyword)
                    and _is_reduced(trait_query, keyword)
                ),
                None,
            )
            reversed_pacing = negated_pacing or reduced_pacing
            if soft_target is not None:
                current = 55 if matched in FAST_PACING_TERMS else 60
            elif reversed_pacing:
                current = 85 if reversed_pacing in SLOW_PACING_TERMS else 35
            else:
                current = 35 if matched in SLOW_PACING_TERMS else 85
        elif soft_target is not None:
            current = (
                100 - soft_target
                if dimension == "darkness" and matched in LIGHT_TONE_TERMS
                else soft_target
            )
        elif dimension == "darkness" and matched in LIGHT_TONE_TERMS:
            current = (
                80
                if negated or _is_reduced(trait_query, matched)
                else 20
            )
        elif negated:
            current = 10
            if excluded_theme := NEGATED_THEME_ALIASES.get(matched):
                exclude_themes.append(excluded_theme)
        else:
            current = _apply_modifier(trait_query, matched, current)

        target[dimension] = current

    limited_violence_target = _limited_violence_target(trait_query)
    if (
        limited_violence_target is not None
        and _requests_action_genre(trait_query)
    ):
        # "Action without violence" is a genre request plus an intensity
        # limit, not a request to exclude all Action movies. Keep the genre
        # signal while scoring toward the least violent candidates.
        include_themes.append("action")
        exclude_themes = [theme for theme in exclude_themes if theme != "action"]
        target["action"] = limited_violence_target
    elif _contains_term(trait_query, "action") and _is_negated(
        trait_query, "action"
    ):
        # Conversely, a direct "without action" must win over a separate
        # positive violence alias rather than being turned back into Action.
        include_themes = [theme for theme in include_themes if theme != "action"]
        exclude_themes.append("action")
        target["action"] = 10

    for genre, (dimension, terms) in GENRE_INTENSITY_RULES.items():
        limited_target = _limited_trait_target(trait_query, terms)
        if limited_target is None or not _requests_genre(trait_query, genre):
            continue
        # A genre can still be requested at a low intensity. Keep Comedy in
        # "comedy without much humor", for example, while honoring the
        # separate DNA limit instead of treating "comedy" as strong humor.
        include_themes.append(genre)
        exclude_themes = [theme for theme in exclude_themes if theme != genre]
        target[dimension] = limited_target

    for term, dimension, adjustment, default in (
        ("darker", "darkness", 25, 65),
        ("lighter", "darkness", -25, 35),
        ("funnier", "humor", 25, 55),
        ("slower", "pacing", -25, 65),
        ("faster", "pacing", 25, 35),
    ):
        if (
            not _contains_term(trait_query, term)
            or _is_negated(trait_query, term)
            or _is_reduced(trait_query, term)
        ):
            continue

        if references and dimension in reference_target:
            baseline = reference_target[dimension]
        elif term in {"darker", "funnier"}:
            # These comparatives are not aliases in the base dimension rules,
            # so retain their standalone defaults when no reference provides
            # a baseline. Lighter/slower/faster were already handled above.
            baseline = target.get(dimension, default)
        else:
            continue
        target[dimension] = max(0, min(100, baseline + adjustment))

    reference_titles = [movie.title for movie in references]
    excluded_titles = [movie.title for movie in excluded_movies]
    reference_label = (
        reference_titles[0]
        if len(reference_titles) == 1
        else f"{', '.join(reference_titles[:-1])} and {reference_titles[-1]}"
    ) if reference_titles else ""
    excluded_label = (
        excluded_titles[0]
        if len(excluded_titles) == 1
        else f"{', '.join(excluded_titles[:-1])} and {excluded_titles[-1]}"
    ) if excluded_titles else ""
    explanation = (
        f"Started from the Movie DNA of {reference_label} and adjusted it using your request."
        if reference_titles
        else f"Excluded {excluded_label} and converted the rest of your request into Movie DNA."
        if excluded_titles
        else "Converted your natural-language request into Movie DNA traits and themes."
    )

    return SearchIntent(
        target_dimensions=target,
        include_themes=sorted(
            theme for theme in set(include_themes)
            # "time travel" already covers "time"; keep only the most specific.
            if not any(
                other != theme and f" {theme} " in f" {other} "
                for other in include_themes
            )
        ),
        exclude_themes=sorted(set(exclude_themes)),
        preferred_countries=preferred_countries,
        languages=languages,
        excluded_languages=excluded_languages,
        excluded_countries=excluded_countries,
        reference_titles=reference_titles,
        excluded_titles=excluded_titles,
        min_year=min_year,
        max_year=max_year,
        prefer_recent=prefer_recent,
        explanation=explanation,
    )


def build_match_reason(movie: MovieDNA, intent: SearchIntent) -> str:
    reasons: List[str] = []

    matched_preferences = matching_preferences(movie, intent.include_themes)
    matched_themes = [
        theme for theme in intent.include_themes
        if _normalize_text(theme) in matched_preferences
    ]
    if matched_themes:
        reasons.append("matches " + ", ".join(matched_themes[:3]))

    if intent.target_dimensions:
        distances = {
            name: dimension_distance(
                movie.dimensions[name], target, directional=not intent.reference_titles,
            )
            for name, target in intent.target_dimensions.items()
            if name in movie.dimensions
        }
        # A merely closest trait can still be far from what the viewer asked
        # for. Use the same distance as scoring and only praise close matches.
        closest = sorted(
            (name for name, gap in distances.items() if gap <= 15),
            key=distances.__getitem__,
        )[:2]
        if closest:
            pretty = [
                (
                    f"low {name.replace('_', ' ')}"
                    if intent.target_dimensions[name] <= 30
                    else name.replace("_", " ")
                )
                for name in closest
            ]
            reasons.append("strong fit for " + " and ".join(pretty))

    if intent.preferred_countries and movie.country in intent.preferred_countries:
        reasons.append(f"fits your {movie.country} preference")

    if (
        intent.min_year is not None
        and intent.min_year == intent.max_year
    ):
        reasons.append(f"released in {intent.min_year}")
    elif intent.min_year is not None and intent.max_year is not None:
        reasons.append(f"released from {intent.min_year} to {intent.max_year}")
    elif intent.min_year is not None:
        reasons.append(f"released in {intent.min_year} or later")
    elif intent.max_year is not None:
        reasons.append(f"released in {intent.max_year} or earlier")

    if reasons:
        return "; ".join(reasons)
    if intent.target_dimensions:
        return "No close match for the requested Movie DNA traits"
    return "overall Movie DNA similarity"
