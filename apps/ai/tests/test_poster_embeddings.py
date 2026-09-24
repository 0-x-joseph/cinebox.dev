import unittest

from scripts.run_poster_embeddings import poster_cache_path


class PosterCachePathTests(unittest.TestCase):
    def test_movie_and_tv_ids_use_distinct_cache_paths(self):
        movie_path = poster_cache_path("/tmp/posters", "movie", 123)
        tv_path = poster_cache_path("/tmp/posters", "tv", 123)

        self.assertEqual(movie_path, "/tmp/posters/movie_123.jpg")
        self.assertEqual(tv_path, "/tmp/posters/tv_123.jpg")
        self.assertNotEqual(movie_path, tv_path)


if __name__ == "__main__":
    unittest.main()
