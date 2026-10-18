import unittest
from datetime import datetime, timedelta
from decimal import Decimal

import numpy as np

from app.repositories.catalog import (
    build_profile_seed_map,
    closest_seed_reasons,
    describe_profile_seed,
    parse_embedding,
    seed_rank,
)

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


class SeedRankTests(unittest.TestCase):
    def _row(self, tmdb_id: int, content_type: str = "movie") -> dict:
        return {"tmdb_id": tmdb_id, "content_type": content_type, "title": f"Title {tmdb_id}"}

    def test_higher_weight_ranks_first(self) -> None:
        seed_map = build_profile_seed_map(
            [
                {"tmdb_id": 1, "content_type": "movie", "weight": 3.0, "action": "like", "created_at": OLDER},
                {"tmdb_id": 2, "content_type": "movie", "weight": 2.0, "action": "watchlist", "created_at": NEWER},
            ]
        )

        winner = max([self._row(1), self._row(2)], key=lambda r: seed_rank(r, seed_map))

        self.assertEqual(winner["tmdb_id"], 1)

    def test_most_recent_interaction_breaks_equal_weights(self) -> None:
        seed_map = build_profile_seed_map(
            [
                {"tmdb_id": 1, "content_type": "movie", "weight": 3.0, "action": "rate", "rating_value": 9.0, "created_at": OLDER},
                {"tmdb_id": 2, "content_type": "movie", "weight": 3.0, "action": "like", "created_at": NEWER},
            ]
        )

        winner = max([self._row(1), self._row(2)], key=lambda r: seed_rank(r, seed_map))

        self.assertEqual(winner["tmdb_id"], 2)

    def test_lowest_id_breaks_remaining_ties(self) -> None:
        seed_map = build_profile_seed_map(
            [
                {"tmdb_id": 20, "content_type": "movie", "weight": 3.0, "action": "like", "created_at": NEWER},
                {"tmdb_id": 10, "content_type": "movie", "weight": 3.0, "action": "like", "created_at": NEWER},
            ]
        )

        winner = max([self._row(20), self._row(10)], key=lambda r: seed_rank(r, seed_map))

        self.assertEqual(winner["tmdb_id"], 10)

    def test_winner_is_independent_of_row_order(self) -> None:
        seed_map = build_profile_seed_map(
            [
                {"tmdb_id": 1, "content_type": "movie", "weight": 3.0, "action": "like", "created_at": OLDER},
                {"tmdb_id": 2, "content_type": "movie", "weight": 3.0, "action": "like", "created_at": NEWER},
                {"tmdb_id": 3, "content_type": "movie", "weight": 1.0, "action": "view", "created_at": NEWER},
            ]
        )
        rows = [self._row(1), self._row(2), self._row(3)]

        for ordering in (rows, list(reversed(rows)), [rows[1], rows[2], rows[0]]):
            winner = max(ordering, key=lambda r: seed_rank(r, seed_map))
            self.assertEqual(winner["tmdb_id"], 2)

    def test_rows_without_a_seed_entry_rank_last(self) -> None:
        seed_map = build_profile_seed_map(
            [
                {"tmdb_id": 1, "content_type": "movie", "weight": 1.0, "action": "view", "created_at": OLDER},
            ]
        )

        winner = max([self._row(1), self._row(99)], key=lambda r: seed_rank(r, seed_map))

        self.assertEqual(winner["tmdb_id"], 1)


class DescribeProfileSeedTests(unittest.TestCase):
    def test_rating_reports_its_value(self) -> None:
        self.assertEqual(
            describe_profile_seed({"action": "rate", "rating_value": 8.5}, "Ted Lasso"),
            "Because you rated Ted Lasso 8.5",
        )

    def test_whole_number_rating_drops_the_decimal(self) -> None:
        self.assertEqual(
            describe_profile_seed({"action": "rate", "rating_value": 8.0}, "Civil War"),
            "Because you rated Civil War 8",
        )

    def test_decimal_ratings_from_postgres_format_cleanly(self) -> None:
        self.assertEqual(
            describe_profile_seed({"action": "rate", "rating_value": Decimal("9.50")}, "The Matrix"),
            "Because you rated The Matrix 9.5",
        )

    def test_rating_without_a_value_still_reads_naturally(self) -> None:
        self.assertEqual(
            describe_profile_seed({"action": "rate", "rating_value": None}, "Reacher"),
            "Because you rated Reacher",
        )

    def test_like_wording(self) -> None:
        self.assertEqual(
            describe_profile_seed({"action": "like"}, "Reacher"),
            "Because you liked Reacher",
        )

    def test_watchlist_wording(self) -> None:
        self.assertEqual(
            describe_profile_seed({"action": "watchlist"}, "The Odyssey"),
            "Because The Odyssey is on your watchlist",
        )

    def test_view_wording(self) -> None:
        self.assertEqual(
            describe_profile_seed({"action": "view"}, "Colony"),
            "Because you watched Colony",
        )

    def test_missing_metadata_falls_back_to_liked(self) -> None:
        self.assertEqual(describe_profile_seed(None, "Hostile"), "Because you liked Hostile")


class ClosestSeedReasonsTests(unittest.TestCase):
    def test_each_result_gets_the_reason_of_its_nearest_seed(self) -> None:
        seeds = [
            ("Comedy Seed", "Because you liked Comedy Seed", np.array([1.0, 0.0], dtype=np.float32)),
            ("Horror Seed", "Because you rated Horror Seed 8", np.array([0.0, 1.0], dtype=np.float32)),
        ]

        reasons = closest_seed_reasons(
            [
                np.array([0.9, 0.1], dtype=np.float32),
                np.array([0.1, 0.9], dtype=np.float32),
            ],
            seeds,
        )

        self.assertEqual(
            reasons,
            ["Because you liked Comedy Seed", "Because you rated Horror Seed 8"],
        )

    def test_ties_resolve_to_the_first_seed_in_the_given_order(self) -> None:
        seeds = [
            ("First", "Because you liked First", np.array([1.0, 0.0], dtype=np.float32)),
            ("Second", "Because you liked Second", np.array([1.0, 0.0], dtype=np.float32)),
        ]

        reasons = closest_seed_reasons([np.array([1.0, 0.0], dtype=np.float32)], seeds)

        self.assertEqual(reasons, ["Because you liked First"])

    def test_no_results_produce_no_reasons(self) -> None:
        seeds = [("A", "Because you liked A", np.array([1.0], dtype=np.float32))]

        self.assertEqual(closest_seed_reasons([], seeds), [])


class ParseEmbeddingTests(unittest.TestCase):
    def test_parses_postgres_vector_literal(self) -> None:
        self.assertEqual(list(parse_embedding("[1.0,2.5,3.0]")), [1.0, 2.5, 3.0])

    def test_accepts_sequences(self) -> None:
        self.assertEqual(list(parse_embedding([1, 2, 3])), [1.0, 2.0, 3.0])


if __name__ == "__main__":
    unittest.main()
