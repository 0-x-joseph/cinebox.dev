import unittest
from unittest.mock import MagicMock, patch

from app.services.embedder import CatalogEmbedder


class CatalogEmbedderLifecycleTests(unittest.TestCase):
    @patch("app.services.embedder.SentenceTransformer")
    def test_vision_model_is_loaded_only_when_poster_embedding_is_requested(
        self, transformer_cls
    ):
        text_model = MagicMock()
        vision_model = MagicMock()
        vision_model.encode.return_value.tolist.return_value = [[0.1] * 512]
        transformer_cls.side_effect = [text_model, vision_model]

        embedder = CatalogEmbedder(
            text_model_name="text-model",
            vision_model_name="vision-model",
        )

        transformer_cls.assert_called_once_with("text-model")
        self.assertFalse(embedder.is_vision_model_loaded())

        result = embedder.generate_poster_embeddings([object()])
        self.assertTrue(embedder.is_vision_model_loaded())
        self.assertEqual(len(result[0]), 512)
        self.assertEqual(
            transformer_cls.call_args_list[1].args,
            ("vision-model",),
        )

        embedder.generate_poster_embeddings([object()])
        self.assertEqual(transformer_cls.call_count, 2)

    @patch("app.services.embedder.SentenceTransformer")
    def test_explicit_load_vision_model(self, transformer_cls):
        text_model = MagicMock()
        vision_model = MagicMock()
        transformer_cls.side_effect = [text_model, vision_model]

        embedder = CatalogEmbedder(
            text_model_name="text-model",
            vision_model_name="vision-model",
        )
        self.assertFalse(embedder.is_vision_model_loaded())

        embedder.load_vision_model()
        self.assertTrue(embedder.is_vision_model_loaded())
        self.assertEqual(transformer_cls.call_count, 2)

        # Idempotent call
        embedder.load_vision_model()
        self.assertEqual(transformer_cls.call_count, 2)


if __name__ == "__main__":
    unittest.main()
