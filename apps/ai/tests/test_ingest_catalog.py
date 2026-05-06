from __future__ import annotations

import unittest

from app.pipelines.ingest_catalog import normalize_catalog_item


class NormalizeCatalogItemTests(unittest.TestCase):
    def test_normalize_movie_payload(self) -> None:
        item = normalize_catalog_item(
            content_type="movie",
            details={
                "id": 550,
                "title": "Fight Club",
                "original_title": "Fight Club",
                "overview": "An insomniac meets a soap maker.",
                "original_language": "en",
                "release_date": "1999-10-15",
                "vote_average": 8.4,
                "vote_count": 28000,
                "popularity": 61.2,
                "adult": False,
                "poster_path": "/poster.jpg",
                "backdrop_path": "/backdrop.jpg",
                "genres": [{"id": 18}, {"id": 53}],
            },
            credits={
                "crew": [
                    {"id": 7467, "name": "David Fincher", "job": "Director"},
                    {"id": 7470, "name": "Jim Uhls", "job": "Writer"},
                ],
                "cast": [
                    {"id": 819, "name": "Edward Norton", "character": "Narrator", "order": 0},
                    {"id": 287, "name": "Brad Pitt", "character": "Tyler Durden", "order": 1},
                ],
            },
            keywords={
                "keywords": [
                    {"id": 825, "name": "support group"},
                    {"id": 9837, "name": "dual identity"},
                ]
            },
        )

        self.assertEqual(item.tmdb_id, 550)
        self.assertEqual(item.content_type, "movie")
        self.assertEqual(item.title, "Fight Club")
        self.assertEqual(item.genre_ids, [18, 53])
        self.assertEqual([person.role_type for person in item.people], ["director", "writer", "cast", "cast"])
        self.assertEqual([keyword.keyword_name for keyword in item.keywords], ["support group", "dual identity"])

    def test_normalize_tv_payload_uses_name_fields(self) -> None:
        item = normalize_catalog_item(
            content_type="tv",
            details={
                "id": 1399,
                "name": "Game of Thrones",
                "original_name": "Game of Thrones",
                "overview": "Nine noble families fight for control.",
                "original_language": "en",
                "first_air_date": "2011-04-17",
                "vote_average": 8.5,
                "vote_count": 24000,
                "popularity": 322.0,
                "poster_path": "/poster.jpg",
                "backdrop_path": "/backdrop.jpg",
                "genre_ids": [10765, 18],
            },
            credits={"crew": [], "cast": []},
            keywords={
                "results": [
                    {"id": 1462, "name": "kingdom"},
                ]
            },
        )

        self.assertEqual(item.title, "Game of Thrones")
        self.assertEqual(item.original_title, "Game of Thrones")
        self.assertEqual(item.release_date, "2011-04-17")
        self.assertEqual(item.genre_ids, [10765, 18])
        self.assertEqual([keyword.keyword_name for keyword in item.keywords], ["kingdom"])

    def test_normalize_people_deduplicates_same_role_rows(self) -> None:
        item = normalize_catalog_item(
            content_type="movie",
            details={
                "id": 10,
                "title": "Sample",
                "original_title": "Sample",
                "overview": "",
                "genres": [],
            },
            credits={
                "crew": [
                    {"id": 1, "name": "Writer One", "job": "Writer"},
                    {"id": 1, "name": "Writer One", "job": "Screenplay"},
                ],
                "cast": [],
            },
            keywords={"keywords": []},
        )

        self.assertEqual(len(item.people), 1)
        self.assertEqual(item.people[0].role_type, "writer")


if __name__ == "__main__":
    unittest.main()
