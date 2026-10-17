import unittest
from datetime import datetime, timedelta

from app.repositories.catalog import build_profile_seed_map

NEWER = datetime(2026, 9, 29, 20, 15, 19)
OLDER = NEWER - timedelta(hours=1)


class BuildProfileSeedMapTests(unittest.TestCase):
    def test_strongest_weight_wins_over_an_older_weaker_event(self) -> None:
        """A newer rating must not be discarded by an older watchlist on the same title."""
        seed = build_profile_seed_map(
            [
                {
                    "tmdb_id": 97546,
                    "content_type": "tv",
                    "weight": 3.0,
                    "action": "rate",
                    "rating_value": 8.5,
                    "created_at": NEWER,
                },
                {
                    "tmdb_id": 97546,
                    "content_type": "tv",
                    "weight": 2.0,
                    "action": "watchlist",
                    "rating_value": None,
                    "created_at": OLDER,
                },
            ]
        )[(97546, "tv")]

        self.assertEqual(seed["weight"], 3.0)
        self.assertEqual(seed["action"], "rate")
        self.assertEqual(seed["rating_value"], 8.5)

    def test_most_recent_event_describes_equal_weights(self) -> None:
        """When two events share the top weight, the newest one supplies the metadata."""
        seed = build_profile_seed_map(
            [
                {
                    "tmdb_id": 1,
                    "content_type": "movie",
                    "weight": 3.0,
                    "action": "rate",
                    "rating_value": 9.0,
                    "created_at": NEWER,
                },
                {
                    "tmdb_id": 1,
                    "content_type": "movie",
                    "weight": 3.0,
                    "action": "like",
                    "rating_value": None,
                    "created_at": OLDER,
                },
            ]
        )[(1, "movie")]

        self.assertEqual(seed["action"], "rate")
        self.assertEqual(seed["rating_value"], 9.0)

    def test_negative_weights_are_floored(self) -> None:
        seed = build_profile_seed_map(
            [
                {
                    "tmdb_id": 2,
                    "content_type": "movie",
                    "weight": -3.0,
                    "action": "dislike",
                    "rating_value": None,
                    "created_at": NEWER,
                },
            ]
        )[(2, "movie")]

        self.assertEqual(seed["weight"], 0.1)

    def test_movie_and_tv_entries_with_the_same_id_stay_separate(self) -> None:
        seed_map = build_profile_seed_map(
            [
                {
                    "tmdb_id": 3,
                    "content_type": "movie",
                    "weight": 3.0,
                    "action": "like",
                    "rating_value": None,
                    "created_at": NEWER,
                },
                {
                    "tmdb_id": 3,
                    "content_type": "tv",
                    "weight": 1.0,
                    "action": "view",
                    "rating_value": None,
                    "created_at": NEWER,
                },
            ]
        )

        self.assertEqual(seed_map[(3, "movie")]["weight"], 3.0)
        self.assertEqual(seed_map[(3, "tv")]["weight"], 1.0)

    def test_empty_input_returns_empty_map(self) -> None:
        self.assertEqual(build_profile_seed_map([]), {})


if __name__ == "__main__":
    unittest.main()
