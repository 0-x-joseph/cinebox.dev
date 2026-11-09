import threading
import time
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

    @patch("app.services.embedder.SentenceTransformer")
    def test_vision_model_is_loaded_once_under_concurrency(self, transformer_cls):
        text_model = MagicMock()
        vision_calls: list[str] = []
        load_started = threading.Event()
        release_load = threading.Event()

        def factory(name: str):
            vision_calls.append(name)
            if name == "vision-model":
                load_started.set()
                release_load.wait(timeout=2)
            return text_model if name == "text-model" else MagicMock()

        transformer_cls.side_effect = factory
        embedder = CatalogEmbedder(
            text_model_name="text-model",
            vision_model_name="vision-model",
        )

        barrier = threading.Barrier(8)
        errors: list[Exception] = []

        def load() -> None:
            barrier.wait()
            try:
                embedder.load_vision_model()
            except Exception as exc:  # pragma: no cover - surfaced below
                errors.append(exc)

        threads = [threading.Thread(target=load) for _ in range(8)]
        for thread in threads:
            thread.start()
        self.assertTrue(load_started.wait(timeout=2))
        time.sleep(0.05)
        release_load.set()
        for thread in threads:
            thread.join(timeout=2)

        self.assertFalse(errors)
        self.assertEqual(vision_calls.count("vision-model"), 1)
        self.assertTrue(embedder.is_vision_model_loaded())


if __name__ == "__main__":
    unittest.main()
