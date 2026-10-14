import os
import unittest

import psycopg
from psycopg.rows import dict_row

from app.core.db import validate_test_database
from app.repositories.catalog import CatalogRepository
from app.repositories.interaction import (
    InteractionRepository,
    calculate_interaction_weight,
)

TEST_DB_URL = os.getenv("TEST_DB_URL", "postgresql://postgres:postgres@localhost:5432/cinebox_ai_test")


def is_postgres_available():
    try:
        with psycopg.connect(TEST_DB_URL):
            pass
        return True
    except Exception:
        return False


class InteractionWeightTests(unittest.TestCase):
    def test_weights(self):
        self.assertEqual(calculate_interaction_weight("like"), 3.0)
        self.assertEqual(calculate_interaction_weight("watchlist"), 2.0)
        self.assertEqual(calculate_interaction_weight("view"), 1.0)
        self.assertEqual(calculate_interaction_weight("dislike"), -3.0)
        self.assertEqual(calculate_interaction_weight("rate", 7.0), 3.0)
        self.assertEqual(calculate_interaction_weight("rate", 10.0), 3.0)
        self.assertEqual(calculate_interaction_weight("rate", 5.0), 1.0)
        self.assertEqual(calculate_interaction_weight("rate", 6.9), 1.0)
        self.assertEqual(calculate_interaction_weight("rate", 0.0), -3.0)
        self.assertEqual(calculate_interaction_weight("rate", 4.9), -3.0)

    def test_analytics_actions_return_neutral_weight(self):
        for action in [
            "search_query",
            "removed_watchlist",
            "liked_review",
            "downvote_comment",
            "edit_review",
            "delete_review",
            "comment",
        ]:
            self.assertEqual(calculate_interaction_weight(action), 0.0)

    def test_invalid_weights_are_rejected(self):
        with self.assertRaises(ValueError):
            calculate_interaction_weight("rate")
        with self.assertRaises(ValueError):
            calculate_interaction_weight("rate", 10.1)
        with self.assertRaises(ValueError):
            calculate_interaction_weight("unknown")


@unittest.skipUnless(is_postgres_available(), "PostgreSQL is not running on localhost")
class InteractionRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        validate_test_database(TEST_DB_URL)
        self.connection = psycopg.connect(TEST_DB_URL, row_factory=dict_row)
        CatalogRepository(self.connection).init_schema()
        self.connection.execute("DELETE FROM interactions WHERE user_id LIKE 'u%' OR user_id LIKE 'user%';")
        self.repository = InteractionRepository(self.connection)

        # Insert dummy catalog items for co-occurrence test
        self.connection.execute(
            """
            INSERT INTO catalog_items (tmdb_id, content_type, title, original_title, overview, adult)
            VALUES 
                (100, 'movie', 'Inception', 'Inception', 'A thief steals corporate secrets...', 0),
                (101, 'movie', 'Interstellar', 'Interstellar', 'Explorers travel through a wormhole...', 0),
                (102, 'movie', 'The Prestige', 'The Prestige', 'Two stage magicians engage in rivalry...', 0)
            ON CONFLICT (tmdb_id, content_type) DO NOTHING;
            """
        )
        self.connection.commit()

    def tearDown(self) -> None:
        self.connection.close()

    def test_record_and_get_user_interactions(self):
        interaction_id = self.repository.record_interaction(
            user_id="user_1",
            tmdb_id=100,
            content_type="movie",
            action="like",
        )
        self.assertIsInstance(interaction_id, int)

        interactions = self.repository.get_user_interactions("user_1")
        self.assertEqual(len(interactions), 1)
        self.assertEqual(interactions[0]["tmdb_id"], 100)
        self.assertEqual(interactions[0]["content_type"], "movie")
        self.assertEqual(interactions[0]["action"], "like")
        self.assertEqual(interactions[0]["weight"], 3.0)

    def test_platform_stats_and_cooccurrences(self):
        # user_1 likes 100 and 101
        self.repository.record_interaction("u1", 100, "movie", "like")
        self.repository.record_interaction("u1", 101, "movie", "like")

        # user_2 likes 100 and 101
        self.repository.record_interaction("u2", 100, "movie", "like")
        self.repository.record_interaction("u2", 101, "movie", "watchlist")

        # user_3 likes only 102
        self.repository.record_interaction("u3", 102, "movie", "like")

        stats = self.repository.get_platform_stats()
        self.assertEqual(stats["total_positive_interactions"], 5)
        self.assertEqual(stats["distinct_active_users"], 3)

        # Query co-occurrences for seed 100
        cooccurrences = self.repository.get_item_cooccurrences(
            seed_items=[(100, "movie")],
            exclude_user_id="u4",
            min_support=2,
            limit=5,
        )
        self.assertEqual(len(cooccurrences), 1)
        self.assertEqual(cooccurrences[0]["tmdb_id"], 101)
        self.assertEqual(cooccurrences[0]["support_count"], 2)
        self.assertIn("Users who enjoyed Inception also liked this", cooccurrences[0]["reason"])

    def test_bulk_insert_interactions(self):
        records = [
            {"user_id": "u_bulk", "tmdb_id": 100, "content_type": "movie", "action": "like", "rating_value": None, "created_at": None},
            {"user_id": "u_bulk", "tmdb_id": 101, "content_type": "movie", "action": "rate", "rating_value": 9.0, "created_at": None},
            {"user_id": "u_bulk", "tmdb_id": 102, "content_type": "movie", "action": "dislike", "rating_value": None, "created_at": None},
        ]
        inserted = self.repository.bulk_insert_interactions(records)
        self.assertEqual(inserted, 3)

        interactions = self.repository.get_user_interactions("u_bulk")
        self.assertEqual(len(interactions), 3)
        actions = {i["action"] for i in interactions}
        self.assertEqual(actions, {"like", "rate", "dislike"})

    def test_user_profile_analytics_queries(self):
        self.connection.execute("DELETE FROM catalog_item_genres WHERE catalog_tmdb_id IN (100, 101, 102);")
        # Insert genres for item 100 (Sci-Fi: 878, Action: 28) and item 101 (Sci-Fi: 878)
        self.connection.execute(
            """
            INSERT INTO catalog_item_genres (catalog_tmdb_id, content_type, genre_id)
            VALUES (100, 'movie', 878), (100, 'movie', 28), (101, 'movie', 878)
            ON CONFLICT DO NOTHING;
            """
        )
        self.connection.execute(
            """
            UPDATE catalog_items SET release_date = '2010-07-16', vote_average = 8.4 WHERE tmdb_id = 100;
            UPDATE catalog_items SET release_date = '2014-11-07', vote_average = 8.6 WHERE tmdb_id = 101;
            """
        )
        self.connection.commit()

        # Seed rich user interactions
        self.repository.record_interaction("u_analytics", 100, "movie", "like")
        self.repository.record_interaction("u_analytics", 101, "movie", "rate", rating_value=9.0)
        self.repository.record_interaction("u_analytics", 102, "movie", "view")
        self.repository.record_interaction("u_analytics", 100, "movie", "search_query")

        # Test genre affinity
        genres = self.repository.get_user_genre_affinity("u_analytics")
        self.assertTrue(len(genres) >= 1)
        top_genre_id = genres[0]["genre_id"]
        self.assertEqual(top_genre_id, 878)  # Sci-Fi appears in both 100 and 101
        self.assertTrue(genres[0]["share_percentage"] > 0)

        # Test rating distribution
        ratings = self.repository.get_user_rating_distribution("u_analytics")
        self.assertEqual(len(ratings), 1)
        self.assertEqual(ratings[0]["rating_bucket"], 9)
        self.assertEqual(ratings[0]["count"], 1)

        # Test decade breakdown
        decades = self.repository.get_user_decade_breakdown("u_analytics")
        self.assertTrue(len(decades) >= 1)
        self.assertEqual(decades[0]["decade"], "2010s")

        # Test activity summary
        activity = self.repository.get_user_activity_summary("u_analytics")
        self.assertEqual(activity["total_events"], 4)
        self.assertEqual(activity["total_likes"], 1)
        self.assertEqual(activity["total_ratings"], 1)
        self.assertEqual(activity["total_views"], 1)
        self.assertEqual(activity["total_searches"], 1)
        self.assertEqual(activity["average_rating"], 9.0)
        self.assertIn("search_query", activity["action_breakdown"])

        # Test content-type breakdown
        content_types = self.repository.get_user_content_type_breakdown("u_analytics")
        self.assertEqual(content_types["total_items"], 4)
        self.assertEqual(content_types["movie"]["count"], 4)
        self.assertEqual(content_types["movie"]["percentage"], 100.0)
        self.assertEqual(content_types["tv"]["count"], 0)
        self.assertEqual(content_types["preferred_type"], "movie")

        # Test content-type breakdown cold start
        empty_types = self.repository.get_user_content_type_breakdown("u_ghost")
        self.assertEqual(empty_types["total_items"], 0)
        self.assertIsNone(empty_types["preferred_type"])

        # Test critic divergence
        critic = self.repository.get_user_critic_divergence("u_analytics")
        self.assertEqual(critic["rated_titles_count"], 1)
        self.assertEqual(critic["user_average"], 9.0)
        self.assertIsNotNone(critic["catalog_average"])
        self.assertIn(critic["critic_persona"], ["Generous Enthusiast", "Optimistic Viewer", "Consensus Aligned", "Selective Critic", "Tough Critic"])

        # Test critic divergence cold start
        empty_critic = self.repository.get_user_critic_divergence("u_ghost")
        self.assertEqual(empty_critic["rated_titles_count"], 0)
        self.assertIsNone(empty_critic["user_average"])
        self.assertEqual(empty_critic["critic_persona"], "Unrated Explorer")

        # Test temporal patterns
        temporal = self.repository.get_user_temporal_patterns("u_analytics")
        self.assertEqual(temporal["total_events"], 4)
        self.assertIsNotNone(temporal["peak_time_of_day"])
        self.assertIsNotNone(temporal["peak_day_of_week"])
        self.assertIn("morning", temporal["time_of_day_breakdown"])
        self.assertIn("evening", temporal["time_of_day_breakdown"])

        # Test temporal patterns cold start
        empty_temporal = self.repository.get_user_temporal_patterns("u_ghost")
        self.assertEqual(empty_temporal["total_events"], 0)
        self.assertIsNone(empty_temporal["peak_time_of_day"])
        self.assertIsNone(empty_temporal["peak_day_of_week"])
        self.assertEqual(empty_temporal["time_of_day_breakdown"]["morning"]["count"], 0)


if __name__ == "__main__":
    unittest.main()
