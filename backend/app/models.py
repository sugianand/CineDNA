from datetime import date
from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, Field, StrictInt, field_validator, model_validator

from app.dimensions import MOVIE_DNA_DIMENSIONS


class MovieDNA(BaseModel):
    title: str
    year: StrictInt = Field(ge=0)
    country: str
    genres: List[str]
    themes: List[str]
    dimensions: Dict[str, StrictInt]
    summary: str
    source: str = "cinedna"
    source_id: Optional[str] = None
    original_title: Optional[str] = None
    poster_url: Optional[str] = None
    # Used for filtering and ranking only; never part of a response.
    release_date: Optional[date] = Field(default=None, exclude=True)
    original_language: Optional[str] = Field(default=None, exclude=True)
    vote_count: Optional[int] = Field(default=None, exclude=True)

    @field_validator("dimensions")
    @classmethod
    def validate_dimension_scores(cls, value):
        if any(score < 0 or score > 100 for score in value.values()):
            raise ValueError("Movie DNA dimensions must be between 0 and 100")
        unsupported = sorted(set(value) - MOVIE_DNA_DIMENSIONS)
        if unsupported:
            raise ValueError(
                "Unsupported Movie DNA dimensions: " + ", ".join(unsupported)
            )
        return value


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    # Above 20 only vibe searches return more; title matches stop at 20.
    limit: StrictInt = Field(default=6, ge=1, le=60)
    mode: Literal["auto", "vibe", "title"] = "auto"
    reference_movie: Optional[MovieDNA] = None

    @field_validator("query", mode="before")
    @classmethod
    def normalize_query(cls, value):
        if isinstance(value, str):
            return " ".join(value.split())
        return value

    @model_validator(mode="after")
    def validate_vibe_query(self):
        if self.mode == "vibe" and len(self.query) < 3:
            raise ValueError("vibe searches must contain at least 3 characters")
        if self.reference_movie is not None:
            if not self.reference_movie.dimensions:
                raise ValueError("reference movie DNA dimensions must not be empty")
            if any(
                not value.strip()
                for value in (
                    self.reference_movie.title,
                    self.reference_movie.country,
                )
            ):
                raise ValueError(
                    "reference movie title and country must not be blank"
                )
            if any(
                not genre.strip() for genre in self.reference_movie.genres
            ):
                raise ValueError(
                    "reference movie genres must not contain blank values"
                )
            if any(not theme.strip() for theme in self.reference_movie.themes):
                raise ValueError("reference movie themes must not contain blank values")
        return self


class SearchIntent(BaseModel):
    target_dimensions: Dict[str, int]
    include_themes: List[str] = []
    exclude_themes: List[str] = []
    explanation: str = ""
    preferred_countries: List[str] = []
    # ISO 639-1 codes the viewer named; a hard filter when present.
    languages: List[str] = []
    excluded_languages: List[str] = []
    excluded_countries: List[str] = []
    reference_titles: List[str] = []
    excluded_titles: List[str] = []
    min_year: Optional[int] = None
    max_year: Optional[int] = None
    prefer_recent: bool = False


class SearchResult(BaseModel):
    movie: MovieDNA
    score: float
    why: str


class SearchResponse(BaseModel):
    query: str
    intent: SearchIntent
    results: List[SearchResult]
    ai_provider: str


class TasteRequest(BaseModel):
    """Movies a viewer rated, used to build a personal "For you" list."""

    liked: List[MovieDNA] = Field(default_factory=list, max_length=60)
    disliked: List[MovieDNA] = Field(default_factory=list, max_length=60)
    limit: StrictInt = Field(default=12, ge=1, le=60)
