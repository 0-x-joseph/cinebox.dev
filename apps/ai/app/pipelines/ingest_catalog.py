"""TMDB catalog ingestion, normalization and JIT item fetching."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

from app.core.tmdb import (
    TMDBClient,
)

CONTENT_TYPES = ("movie", "tv")


# -----------------------------------------------------------------------
# Data models and quality gate
# -----------------------------------------------------------------------

class IngestQualityGateError(ValueError):
    """Raised when an ingested item fails quality gate criteria."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


def validate_item_quality(details: dict[str, Any], content_type: str) -> None:
    """
    Enforces catalog quality gate:
    1. Must not be adult content.
    2. Must have a valid non-empty title/name.
    3. Overview must be present and contain at least 20 non-whitespace characters.
    """
    if details.get("adult", False):
        raise IngestQualityGateError("Adult content flagged")

    title = details.get("title") if content_type == "movie" else details.get("name")
    if not title or not str(title).strip():
        raise IngestQualityGateError("Missing title")

    overview = details.get("overview")
    if not overview or len(str(overview).strip()) < 20:
        raise IngestQualityGateError("Overview missing or under 20 characters")


@dataclass(frozen=True, slots=True)
class CatalogSource:
    name: str
    content_type: str
    path: str
    params: dict[str, str | int] | None = None


CATALOG_SOURCES: tuple[CatalogSource, ...] = (
    CatalogSource("movie_popular", "movie", "/movie/popular"),
    CatalogSource("movie_top_rated", "movie", "/movie/top_rated"),
    CatalogSource("movie_now_playing", "movie", "/movie/now_playing"),
    CatalogSource("movie_upcoming", "movie", "/movie/upcoming"),
    CatalogSource("movie_trending_week", "movie", "/trending/movie/week"),
    CatalogSource("movie_discover_action", "movie", "/discover/movie", {"with_genres": 28}),
    CatalogSource("movie_discover_comedy", "movie", "/discover/movie", {"with_genres": 35}),
    CatalogSource("movie_discover_drama", "movie", "/discover/movie", {"with_genres": 18}),
    CatalogSource("movie_discover_horror", "movie", "/discover/movie", {"with_genres": 27}),
    CatalogSource("movie_discover_scifi", "movie", "/discover/movie", {"with_genres": 878}),
    CatalogSource("movie_discover_romance", "movie", "/discover/movie", {"with_genres": 10749}),
    CatalogSource("movie_discover_thriller", "movie", "/discover/movie", {"with_genres": 53}),
    CatalogSource("movie_discover_animation", "movie", "/discover/movie", {"with_genres": 16}),
    CatalogSource("movie_discover_documentary", "movie", "/discover/movie", {"with_genres": 99}),
    CatalogSource("movie_discover_crime", "movie", "/discover/movie", {"with_genres": 80}),
    CatalogSource("movie_discover_fantasy", "movie", "/discover/movie", {"with_genres": 14}),
    CatalogSource("tv_popular", "tv", "/tv/popular"),
    CatalogSource("tv_top_rated", "tv", "/tv/top_rated"),
    CatalogSource("tv_on_the_air", "tv", "/tv/on_the_air"),
    CatalogSource("tv_airing_today", "tv", "/tv/airing_today"),
    CatalogSource("tv_trending_week", "tv", "/trending/tv/week"),
    CatalogSource("tv_discover_action", "tv", "/discover/tv", {"with_genres": 10759}),
    CatalogSource("tv_discover_comedy", "tv", "/discover/tv", {"with_genres": 35}),
    CatalogSource("tv_discover_drama", "tv", "/discover/tv", {"with_genres": 18}),
    CatalogSource("tv_discover_reality", "tv", "/discover/tv", {"with_genres": 10764}),
    CatalogSource("tv_discover_scifi", "tv", "/discover/tv", {"with_genres": 10765}),
    CatalogSource("tv_discover_animation", "tv", "/discover/tv", {"with_genres": 16}),
    CatalogSource("tv_discover_documentary", "tv", "/discover/tv", {"with_genres": 99}),
    CatalogSource("tv_discover_crime", "tv", "/discover/tv", {"with_genres": 80}),
    CatalogSource("tv_discover_mystery", "tv", "/discover/tv", {"with_genres": 9648}),
    CatalogSource("tv_discover_kids", "tv", "/discover/tv", {"with_genres": 10762}),
)
CATALOG_SOURCE_NAMES = tuple(source.name for source in CATALOG_SOURCES)


@dataclass(slots=True)
class NormalizedPerson:
    person_tmdb_id: int
    person_name: str
    role_type: str
    character_name: str | None = None
    credit_order: int | None = None


@dataclass(slots=True)
class NormalizedKeyword:
    keyword_tmdb_id: int
    keyword_name: str


@dataclass(slots=True)
class NormalizedCatalogItem:
    tmdb_id: int
    content_type: str
    title: str
    original_title: str
    overview: str
    original_language: str | None
    release_date: str | None
    vote_average: float | None
    vote_count: int | None
    popularity: float | None
    adult: bool
    poster_path: str | None
    backdrop_path: str | None
    genre_ids: list[int]
    people: list[NormalizedPerson]
    keywords: list[NormalizedKeyword]

    def to_dict(self) -> dict[str, Any]:
        """Return the item as an ingestion dictionary."""
        return {
            "tmdb_id": self.tmdb_id,
            "content_type": self.content_type,
            "title": self.title,
            "original_title": self.original_title,
            "overview": self.overview,
            "original_language": self.original_language,
            "release_date": self.release_date,
            "vote_average": self.vote_average,
            "vote_count": self.vote_count,
            "popularity": self.popularity,
            "adult": self.adult,
            "poster_path": self.poster_path,
            "backdrop_path": self.backdrop_path,
            "genre_ids": self.genre_ids,
            "people": [
                {
                    "person_tmdb_id": person.person_tmdb_id,
                    "person_name": person.person_name,
                    "role_type": person.role_type,
                    "character_name": person.character_name,
                    "credit_order": person.credit_order,
                }
                for person in self.people
            ],
            "keywords": [
                {
                    "keyword_tmdb_id": keyword.keyword_tmdb_id,
                    "keyword_name": keyword.keyword_name,
                }
                for keyword in self.keywords
            ],
        }


@dataclass(slots=True)
class IngestedCatalogPage:
    source_name: str
    content_type: str
    page: int
    items: list[NormalizedCatalogItem]


# -----------------------------------------------------------------------
# Pipeline
# -----------------------------------------------------------------------

class CatalogIngestionPipeline:
    def __init__(self, tmdb_client: TMDBClient) -> None:
        self._tmdb_client = tmdb_client

    async def ingest_popular(
        self,
        *,
        content_type: str,
        page: int = 1,
        language: str = "en-US",
    ) -> list[NormalizedCatalogItem]:
        """Ingest the configured popular-list sources."""
        self._validate_content_type(content_type)
        source = self._get_source(f"{content_type}_popular")
        return await self.ingest_source(source.name, page=page, language=language)

    async def ingest_source(
        self,
        source_name: str,
        *,
        page: int = 1,
        language: str = "en-US",
    ) -> list[NormalizedCatalogItem]:
        """Ingest one source across the requested pages."""
        source = self._get_source(source_name)
        listing = await self._tmdb_client.get_json(
            source.path,
            params={
                **(source.params or {}),
                "page": page,
                "language": language,
            },
        )

        semaphore = asyncio.Semaphore(15)

        async def _process_item(item: dict[str, Any]) -> NormalizedCatalogItem | None:
            """Normalize and validate one item for persistence."""
            tmdb_id = item.get("id")
            if not isinstance(tmdb_id, int):
                return None

            async with semaphore:
                details, credits, keywords = await self._fetch_item_payloads(
                    content_type=source.content_type,
                    tmdb_id=tmdb_id,
                    language=language,
                )
            return normalize_catalog_item(
                content_type=source.content_type,
                details=details,
                credits=credits,
                keywords=keywords,
            )

        tasks = [_process_item(item) for item in listing.get("results", [])]
        results = await asyncio.gather(*tasks)
        records = [r for r in results if r is not None]

        return records

    async def ingest_sources(
        self,
        *,
        source_names: list[str] | None = None,
        content_types: list[str] | None = None,
        start_page: int = 1,
        pages: int = 1,
        language: str = "en-US",
    ) -> list[NormalizedCatalogItem]:
        """Ingest several sources concurrently."""
        records: list[NormalizedCatalogItem] = []
        seen: set[tuple[int, str]] = set()

        async for batch in self.iter_source_pages(
            source_names=source_names,
            content_types=content_types,
            start_page=start_page,
            pages=pages,
            language=language,
        ):
            for item in batch.items:
                key = (item.tmdb_id, item.content_type)
                if key not in seen:
                    seen.add(key)
                    records.append(item)

        return records

    async def iter_source_pages(
        self,
        *,
        source_names: list[str] | None = None,
        content_types: list[str] | None = None,
        start_page: int = 1,
        pages: int = 1,
        language: str = "en-US",
    ):
        """Yield normalized item batches page by page from one source."""
        if start_page < 1:
            raise ValueError("start_page must be greater than 0")
        if pages < 1:
            raise ValueError("pages must be greater than 0")

        sources = self._select_sources(source_names=source_names, content_types=content_types)
        for source in sources:
            for page in range(start_page, start_page + pages):
                items = await self.ingest_source(source.name, page=page, language=language)
                yield IngestedCatalogPage(
                    source_name=source.name,
                    content_type=source.content_type,
                    page=page,
                    items=items,
                )

    async def _fetch_item_payloads(
        self,
        *,
        content_type: str,
        tmdb_id: int,
        language: str,
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        """Fetch details, credits and keywords for one item asynchronously."""
        payload = await self._tmdb_client.get_json(
            f"/{content_type}/{tmdb_id}",
            params={
                "language": language,
                "append_to_response": "credits,keywords",
            },
        )
        credits = payload.get("credits") if isinstance(payload.get("credits"), dict) else {}
        keywords = payload.get("keywords") if isinstance(payload.get("keywords"), dict) else {}
        return payload, credits, keywords

    async def fetch_single_item(
        self,
        *,
        content_type: str,
        tmdb_id: int,
        language: str = "en-US",
        cast_limit: int = 15,
        apply_quality_gate: bool = False,
    ) -> NormalizedCatalogItem:
        """
        Fetches a single catalog item in 1 TMDB API request with append_to_response.
        Optionally validates against quality gate criteria before normalizing.
        """
        details, credits, keywords = await self._fetch_item_payloads(
            content_type=content_type,
            tmdb_id=tmdb_id,
            language=language,
        )
        return normalize_and_validate_item(
            content_type=content_type,
            details=details,
            credits=credits,
            keywords=keywords,
            apply_quality_gate=apply_quality_gate,
            cast_limit=cast_limit,
        )

    def _fetch_item_payloads_sync(
        self,
        *,
        content_type: str,
        tmdb_id: int,
        language: str,
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        """Fetch details, credits and keywords synchronously for JIT."""
        payload = self._tmdb_client.get_json_sync(
            f"/{content_type}/{tmdb_id}",
            params={
                "language": language,
                "append_to_response": "credits,keywords",
            },
        )
        credits = payload.get("credits") if isinstance(payload.get("credits"), dict) else {}
        keywords = payload.get("keywords") if isinstance(payload.get("keywords"), dict) else {}
        return payload, credits, keywords

    def fetch_single_item_sync(
        self,
        *,
        content_type: str,
        tmdb_id: int,
        language: str = "en-US",
        cast_limit: int = 15,
        apply_quality_gate: bool = False,
    ) -> NormalizedCatalogItem:
        """
        Synchronously fetches a single catalog item in 1 TMDB API request with append_to_response.
        Optionally validates against quality gate criteria before normalizing.
        """
        details, credits, keywords = self._fetch_item_payloads_sync(
            content_type=content_type,
            tmdb_id=tmdb_id,
            language=language,
        )
        return normalize_and_validate_item(
            content_type=content_type,
            details=details,
            credits=credits,
            keywords=keywords,
            apply_quality_gate=apply_quality_gate,
            cast_limit=cast_limit,
        )

    def _validate_content_type(self, content_type: str) -> None:
        """Reject unsupported movie or TV content types."""
        if content_type not in CONTENT_TYPES:
            raise ValueError(f"Unsupported content type: {content_type}")

    def _get_source(self, source_name: str) -> CatalogSource:
        """Return a configured source by name."""
        for source in CATALOG_SOURCES:
            if source.name == source_name:
                return source
        raise ValueError(f"Unsupported catalog source: {source_name}")

    def _select_sources(
        self,
        *,
        source_names: list[str] | None,
        content_types: list[str] | None,
    ) -> list[CatalogSource]:
        """Resolve requested source names or return the defaults."""
        if content_types:
            for content_type in content_types:
                self._validate_content_type(content_type)

        selected = list(CATALOG_SOURCES)
        if source_names:
            selected = [self._get_source(source_name) for source_name in source_names]

        if content_types:
            requested = set(content_types)
            selected = [source for source in selected if source.content_type in requested]

        return selected


# -----------------------------------------------------------------------
# Normalization
# -----------------------------------------------------------------------

def normalize_catalog_item(
    *,
    content_type: str,
    details: dict[str, Any],
    credits: dict[str, Any],
    keywords: dict[str, Any],
    cast_limit: int = 15,
) -> NormalizedCatalogItem:
    """Normalize one TMDB payload into the catalog row model."""
    title = _pick_value(details, content_type, primary="title", secondary="name")
    original_title = _pick_value(
        details,
        content_type,
        primary="original_title",
        secondary="original_name",
    )
    release_date = _pick_optional_value(
        details,
        content_type,
        primary="release_date",
        secondary="first_air_date",
    )

    return NormalizedCatalogItem(
        tmdb_id=int(details["id"]),
        content_type=content_type,
        title=title,
        original_title=original_title,
        overview=str(details.get("overview") or ""),
        original_language=_optional_str(details.get("original_language")),
        release_date=release_date,
        vote_average=_optional_float(details.get("vote_average")),
        vote_count=_optional_int(details.get("vote_count")),
        popularity=_optional_float(details.get("popularity")),
        adult=bool(details.get("adult", False)),
        poster_path=_optional_str(details.get("poster_path")),
        backdrop_path=_optional_str(details.get("backdrop_path")),
        genre_ids=_extract_genre_ids(details.get("genres") or details.get("genre_ids")),
        people=_normalize_people(credits, cast_limit=cast_limit),
        keywords=_normalize_keywords(keywords),
    )


def normalize_and_validate_item(
    *,
    content_type: str,
    details: dict[str, Any],
    credits: dict[str, Any],
    keywords: dict[str, Any],
    apply_quality_gate: bool = False,
    cast_limit: int = 15,
) -> NormalizedCatalogItem:
    """
    Validates item against quality gate criteria if requested,
    then converts TMDB payloads into NormalizedCatalogItem.
    """
    if apply_quality_gate:
        validate_item_quality(details, content_type)

    return normalize_catalog_item(
        content_type=content_type,
        details=details,
        credits=credits,
        keywords=keywords,
        cast_limit=cast_limit,
    )


# -----------------------------------------------------------------------
# Payload helpers
# -----------------------------------------------------------------------

def _normalize_people(payload: dict[str, Any], cast_limit: int = 15) -> list[NormalizedPerson]:
    """Normalize directors, writers and top-billed cast."""
    people: list[NormalizedPerson] = []
    seen: set[tuple[int, str, str | None, int | None]] = set()

    crew = payload.get("crew", [])
    for member in crew:
        job = member.get("job")
        if job == "Director":
            role_type = "director"
        elif job == "Writer":
            role_type = "writer"
        elif job in {"Screenplay", "Story"}:
            role_type = "writer"
        else:
            continue

        person = _build_person(member, role_type=role_type)
        if person and _remember_person(people, seen, person):
            people.append(person)

    cast = payload.get("cast", [])
    for member in cast[:cast_limit]:
        person = _build_person(member, role_type="cast")
        if person and _remember_person(people, seen, person):
            people.append(person)

    return people


def _remember_person(
    people: list[NormalizedPerson],
    seen: set[tuple[int, str, str | None, int | None]],
    person: NormalizedPerson,
) -> bool:
    """Record a person key and report whether it is new."""
    key = (
        person.person_tmdb_id,
        person.role_type,
        person.character_name,
        person.credit_order,
    )
    if key in seen:
        return False

    seen.add(key)
    return True


def _build_person(
    payload: dict[str, Any],
    *,
    role_type: str,
) -> NormalizedPerson | None:
    """Build one normalized person from a TMDB credit."""
    person_id = payload.get("id")
    person_name = payload.get("name")
    if not isinstance(person_id, int) or not isinstance(person_name, str) or not person_name:
        return None

    return NormalizedPerson(
        person_tmdb_id=person_id,
        person_name=person_name,
        role_type=role_type,
        character_name=_optional_str(payload.get("character")),
        credit_order=_optional_int(payload.get("order")),
    )


def _normalize_keywords(payload: dict[str, Any]) -> list[NormalizedKeyword]:
    """Normalize TMDB keyword payloads."""
    rows = payload.get("keywords")
    if not isinstance(rows, list):
        rows = payload.get("results", [])

    keywords: list[NormalizedKeyword] = []
    for row in rows:
        keyword_id = row.get("id")
        keyword_name = row.get("name")
        if isinstance(keyword_id, int) and isinstance(keyword_name, str) and keyword_name:
            keywords.append(
                NormalizedKeyword(
                    keyword_tmdb_id=keyword_id,
                    keyword_name=keyword_name,
                )
            )

    return keywords


def _extract_genre_ids(raw_genres: Any) -> list[int]:
    """Extract unique integer genre IDs."""
    if not isinstance(raw_genres, list):
        return []

    genre_ids: list[int] = []
    seen: set[int] = set()
    for row in raw_genres:
        gid = None
        if isinstance(row, int):
            gid = row
        elif isinstance(row, dict) and isinstance(row.get("id"), int):
            gid = row["id"]
        if gid is not None and gid not in seen:
            seen.add(gid)
            genre_ids.append(gid)

    return genre_ids


def _pick_value(
    payload: dict[str, Any],
    content_type: str,
    *,
    primary: str,
    secondary: str,
) -> str:
    """Return a required title field, or raise when both variants are empty."""
    value = _pick_optional_value(
        payload,
        content_type,
        primary=primary,
        secondary=secondary,
    )
    if value is None:
        raise ValueError(f"Missing required title field for {content_type}")
    return value


def _pick_optional_value(
    payload: dict[str, Any],
    content_type: str,
    *,
    primary: str,
    secondary: str,
) -> str | None:
    """Return the first non-empty title variant for the content type."""
    key = primary if content_type == "movie" else secondary
    fallback_key = secondary if key == primary else primary

    value = _optional_str(payload.get(key))
    if value is not None:
        return value
    return _optional_str(payload.get(fallback_key))


def _optional_str(value: Any) -> str | None:
    """Return a non-empty string or None."""
    if isinstance(value, str) and value:
        return value
    return None


def _optional_int(value: Any) -> int | None:
    """Return an integer or None."""
    if isinstance(value, int):
        return value
    return None


def _optional_float(value: Any) -> float | None:
    """Return a float or None."""
    if isinstance(value, int | float):
        return float(value)
    return None
