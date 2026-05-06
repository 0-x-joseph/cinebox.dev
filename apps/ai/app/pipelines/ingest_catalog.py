from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.core.tmdb import TMDBClient

CONTENT_TYPES = ("movie", "tv")
DISCOVERY_PATHS = {
    "movie": "/movie/popular",
    "tv": "/tv/popular",
}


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
        self._validate_content_type(content_type)

        listing = await self._tmdb_client.get_json(
            DISCOVERY_PATHS[content_type],
            params={
                "page": page,
                "language": language,
            },
        )

        records: list[NormalizedCatalogItem] = []
        for item in listing.get("results", []):
            tmdb_id = item.get("id")
            if not isinstance(tmdb_id, int):
                continue

            details, credits, keywords = await self._fetch_item_payloads(
                content_type=content_type,
                tmdb_id=tmdb_id,
                language=language,
            )
            records.append(
                normalize_catalog_item(
                    content_type=content_type,
                    details=details,
                    credits=credits,
                    keywords=keywords,
                )
            )

        return records

    async def _fetch_item_payloads(
        self,
        *,
        content_type: str,
        tmdb_id: int,
        language: str,
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        details = await self._tmdb_client.get_json(
            f"/{content_type}/{tmdb_id}",
            params={"language": language},
        )
        credits = await self._tmdb_client.get_json(
            f"/{content_type}/{tmdb_id}/credits",
            params={"language": language},
        )
        keywords = await self._tmdb_client.get_json(
            f"/{content_type}/{tmdb_id}/keywords",
            params={"language": language},
        )
        return details, credits, keywords

    def _validate_content_type(self, content_type: str) -> None:
        if content_type not in CONTENT_TYPES:
            raise ValueError(f"Unsupported content type: {content_type}")


def normalize_catalog_item(
    *,
    content_type: str,
    details: dict[str, Any],
    credits: dict[str, Any],
    keywords: dict[str, Any],
) -> NormalizedCatalogItem:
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
        people=_normalize_people(credits),
        keywords=_normalize_keywords(keywords),
    )


def _normalize_people(payload: dict[str, Any]) -> list[NormalizedPerson]:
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
    for member in cast[:8]:
        person = _build_person(member, role_type="cast")
        if person and _remember_person(people, seen, person):
            people.append(person)

    return people


def _remember_person(
    people: list[NormalizedPerson],
    seen: set[tuple[int, str, str | None, int | None]],
    person: NormalizedPerson,
) -> bool:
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
    if not isinstance(raw_genres, list):
        return []

    genre_ids: list[int] = []
    for row in raw_genres:
        if isinstance(row, int):
            genre_ids.append(row)
        elif isinstance(row, dict) and isinstance(row.get("id"), int):
            genre_ids.append(row["id"])

    return genre_ids


def _pick_value(
    payload: dict[str, Any],
    content_type: str,
    *,
    primary: str,
    secondary: str,
) -> str:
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
    key = primary if content_type == "movie" else secondary
    fallback_key = secondary if key == primary else primary

    value = _optional_str(payload.get(key))
    if value is not None:
        return value
    return _optional_str(payload.get(fallback_key))


def _optional_str(value: Any) -> str | None:
    if isinstance(value, str) and value:
        return value
    return None


def _optional_int(value: Any) -> int | None:
    if isinstance(value, int):
        return value
    return None


def _optional_float(value: Any) -> float | None:
    if isinstance(value, int | float):
        return float(value)
    return None
