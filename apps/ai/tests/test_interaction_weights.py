import unittest

from app.repositories.interaction import calculate_interaction_weight
from app.services.interaction_weights import (
    ALL_VALID_ACTIONS,
    BUCKET_ORDER,
    BUCKET_WEIGHTS,
    bucket_for,
)


class InteractionWeightBucketTests(unittest.TestCase):
    def test_bucket_order_matches_production_policy(self) -> None:
        self.assertEqual(
            BUCKET_ORDER,
            (
                "view",
                "watchlist",
                "like",
                "rate_high",
                "rate_mid",
                "rate_low",
                "dislike",
            ),
        )
        self.assertEqual(
            set(BUCKET_WEIGHTS),
            set(BUCKET_ORDER),
        )

    def test_production_weights_are_preserved(self) -> None:
        expected = {
            "view": 1.0,
            "watchlist": 2.0,
            "like": 3.0,
            "rate_high": 3.0,
            "rate_mid": 1.0,
            "rate_low": -3.0,
            "dislike": -3.0,
        }
        self.assertEqual(BUCKET_WEIGHTS, expected)

    def test_action_and_rating_boundaries(self) -> None:
        self.assertEqual(calculate_interaction_weight("view"), 1.0)
        self.assertEqual(calculate_interaction_weight("watchlist"), 2.0)
        self.assertEqual(calculate_interaction_weight("like"), 3.0)
        self.assertEqual(calculate_interaction_weight("dislike"), -3.0)
        for rating, bucket, weight in (
            (10.0, "rate_high", 3.0),
            (7.0, "rate_high", 3.0),
            (6.9, "rate_mid", 1.0),
            (5.0, "rate_mid", 1.0),
            (4.9, "rate_low", -3.0),
            (0.0, "rate_low", -3.0),
        ):
            with self.subTest(rating=rating):
                self.assertEqual(bucket_for("rate", rating), bucket)
                self.assertEqual(calculate_interaction_weight("rate", rating), weight)

    def test_analytics_actions_have_no_weight_bucket(self) -> None:
        for action in ALL_VALID_ACTIONS - {
            "view",
            "watchlist",
            "like",
            "dislike",
            "rate",
        }:
            with self.subTest(action=action):
                self.assertIsNone(bucket_for(action))
                self.assertEqual(calculate_interaction_weight(action), 0.0)

    def test_invalid_rate_and_unknown_action_are_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "rating_value is required"):
            calculate_interaction_weight("rate")
        with self.assertRaisesRegex(ValueError, "between 0 and 10"):
            calculate_interaction_weight("rate", 10.1)
        with self.assertRaisesRegex(ValueError, "Unsupported interaction action"):
            calculate_interaction_weight("unknown")


if __name__ == "__main__":
    unittest.main()
