import unittest
from unittest.mock import MagicMock

from app.services.recommender import HybridRecommenderService


class HybridRecommenderServiceTests(unittest.TestCase):
    def setUp(self):
        self.mock_catalog_repo = MagicMock()
        self.mock_interaction_repo = MagicMock()
        self.service = HybridRecommenderService(
            catalog_repository=self.mock_catalog_repo,
            interaction_repository=self.mock_interaction_repo,
        )

    def test_pure_cold_start_n_zero(self):
        """User with 0 interactions should receive popular-fallback."""
        self.mock_interaction_repo.get_user_interactions.return_value = []
        self.mock_interaction_repo.get_user_interacted_keys.return_value = set()
        self.mock_catalog_repo.get_popular_items.return_value = [
            {"tmdb_id": 10, "content_type": "movie", "title": "Popular Movie", "score": 0.9, "reason": "Popular on CineBox"}
        ]

        response = self.service.recommend_for_you("user-cold", limit=5, offset=0)
        self.assertEqual(response["source"], "popular-fallback")
        self.assertEqual(len(response["results"]), 1)
        self.assertEqual(response["results"][0]["tmdb_id"], 10)
        self.mock_catalog_repo.get_popular_items.assert_called_once_with(limit=5, offset=0, exclude_keys=set())

    def test_sparse_interactions_n_less_than_3(self):
        """User with 1 or 2 interactions should receive content-based recommendations."""
        self.mock_interaction_repo.get_user_interactions.return_value = [
            {"tmdb_id": 100, "content_type": "movie", "action": "like", "weight": 3.0}
        ]
        self.mock_interaction_repo.get_user_interacted_keys.return_value = {(100, "movie")}
        self.mock_interaction_repo.get_platform_stats.return_value = {
            "total_positive_interactions": 100,
            "distinct_active_users": 10,
        }
        self.mock_catalog_repo.recommend_by_profile_embedding.return_value = [
            {"tmdb_id": 101, "content_type": "movie", "title": "Similar Movie", "score": 0.85, "reason": "Because you liked Inception"}
        ]

        response = self.service.recommend_for_you("user-sparse", limit=10, offset=0)
        self.assertEqual(response["source"], "content-based")
        self.assertEqual(len(response["results"]), 1)
        self.assertEqual(response["results"][0]["tmdb_id"], 101)

    def test_platform_data_insufficiency_guard(self):
        """User with N=10 interactions but platform has <50 interactions should fall back to content-based."""
        self.mock_interaction_repo.get_user_interactions.return_value = [
            {"tmdb_id": i, "content_type": "movie", "action": "like", "weight": 3.0}
            for i in range(10)
        ]
        self.mock_interaction_repo.get_user_interacted_keys.return_value = {(i, "movie") for i in range(10)}
        # Platform has insufficient interactions (only 20 interactions across 2 users)
        self.mock_interaction_repo.get_platform_stats.return_value = {
            "total_positive_interactions": 20,
            "distinct_active_users": 2,
        }
        self.mock_catalog_repo.recommend_by_profile_embedding.return_value = [
            {"tmdb_id": 200, "content_type": "movie", "title": "Profile Movie", "score": 0.88, "reason": "Because you liked Movie 0"}
        ]

        response = self.service.recommend_for_you("user-active-on-young-platform", limit=10, offset=0)
        self.assertEqual(response["source"], "content-based")
        self.assertEqual(response["results"][0]["tmdb_id"], 200)

    def test_hybrid_blending_established_user(self):
        """Established user (N=10) on mature platform should blend CF and content signals as hybrid."""
        self.mock_interaction_repo.get_user_interactions.return_value = [
            {"tmdb_id": i, "content_type": "movie", "action": "like", "weight": 3.0}
            for i in range(10)
        ]
        self.mock_interaction_repo.get_user_interacted_keys.return_value = {(i, "movie") for i in range(10)}
        self.mock_interaction_repo.get_platform_stats.return_value = {
            "total_positive_interactions": 200,
            "distinct_active_users": 25,
        }

        self.mock_interaction_repo.get_item_cooccurrences.return_value = [
            {
                "tmdb_id": 300,
                "content_type": "movie",
                "title": "CF Movie",
                "score": 0.9,
                "reason": "Users who enjoyed Movie 0 also liked this",
            }
        ]
        self.mock_catalog_repo.recommend_by_profile_embedding.return_value = [
            {
                "tmdb_id": 300,
                "content_type": "movie",
                "title": "CF Movie",
                "score": 0.8,
                "reason": "Because you liked Movie 0",
            },
            {
                "tmdb_id": 301,
                "content_type": "movie",
                "title": "Content Only Movie",
                "score": 0.75,
                "reason": "Because you liked Movie 1",
            },
        ]

        response = self.service.recommend_for_you("user-established", limit=10, offset=0)
        self.assertEqual(response["source"], "hybrid")
        self.assertEqual(len(response["results"]), 2)
        # item 300 gets blended: 0.7 * 0.9 (cf) + 0.3 * 0.8 (content) = 0.63 + 0.24 = 0.87
        self.assertEqual(response["results"][0]["tmdb_id"], 300)
        self.assertEqual(response["results"][0]["score"], 0.87)
        self.assertEqual(response["results"][0]["reason"], "Users who enjoyed Movie 0 also liked this")


    def test_hybrid_label_requires_collaborative_candidates(self):
        """Established user on a mature platform is content-based when CF finds nothing."""
        self.mock_interaction_repo.get_user_interactions.return_value = [
            {"tmdb_id": i, "content_type": "movie", "action": "like", "weight": 3.0}
            for i in range(10)
        ]
        self.mock_interaction_repo.get_user_interacted_keys.return_value = {(i, "movie") for i in range(10)}
        self.mock_interaction_repo.get_platform_stats.return_value = {
            "total_positive_interactions": 200,
            "distinct_active_users": 25,
        }
        self.mock_interaction_repo.get_item_cooccurrences.return_value = []
        self.mock_catalog_repo.recommend_by_profile_embedding.return_value = [
            {
                "tmdb_id": 400,
                "content_type": "movie",
                "title": "Content Movie",
                "score": 0.8,
                "reason": "Because you liked Movie 0",
            }
        ]

        response = self.service.recommend_for_you("user-no-overlap", limit=10, offset=0)

        self.assertEqual(response["source"], "content-based")
        self.assertEqual(len(response["results"]), 1)


if __name__ == "__main__":
    unittest.main()
