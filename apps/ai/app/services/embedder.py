"""Text and poster embedding models and document assembly."""

import threading

from sentence_transformers import SentenceTransformer

from app.pipelines.ingest_catalog import NormalizedCatalogItem

# We map genre IDs to names based on TMDB's standard list for text representation
GENRE_MAP = {
    28: "Action",
    12: "Adventure",
    16: "Animation",
    35: "Comedy",
    80: "Crime",
    99: "Documentary",
    18: "Drama",
    10751: "Family",
    14: "Fantasy",
    36: "History",
    27: "Horror",
    10402: "Music",
    9648: "Mystery",
    10749: "Romance",
    878: "Science Fiction",
    10770: "TV Movie",
    53: "Thriller",
    10752: "War",
    37: "Western",
    10759: "Action & Adventure",
    10762: "Kids",
    10763: "News",
    10764: "Reality",
    10765: "Sci-Fi & Fantasy",
    10766: "Soap",
    10767: "Talk",
    10768: "War & Politics",
}

class CatalogEmbedder:
    def __init__(self, text_model_name: str = "all-MiniLM-L6-v2", vision_model_name: str = "clip-ViT-B-32") -> None:
        # SentenceTransformer will download the model to ~/.cache/huggingface on first run
        self._text_model = SentenceTransformer(text_model_name)
        self._vision_model_name = vision_model_name
        self._vision_model = None
        self._vision_model_lock = threading.Lock()

        # The embedding version allows us to re-embed items if we ever change the model
        # or the build_text_document logic. v2 = title-last document formulation
        # (commit 3253399); the v1 catalog was embedded title-first.
        self.embedding_version = 2
        self.poster_embedding_version = 1

    # -----------------------------------------------------------------------
    # Text embeddings
    # -----------------------------------------------------------------------

    def build_text_document(self, item: NormalizedCatalogItem) -> str:
        """
        Constructs a dense semantic representation of the catalog item for RAG and search.
        Includes title, overview, genres, key cast, director, and keywords.
        """
        parts = []

        genres = [GENRE_MAP.get(gid) for gid in item.genre_ids if gid in GENRE_MAP]
        if genres:
            parts.append(f"Genres: {', '.join(genres)}")

        if item.overview:
            parts.append(f"Overview: {item.overview}")

        if item.keywords:
            keywords = [k.keyword_name for k in item.keywords[:10]]
            parts.append(f"Keywords: {', '.join(keywords)}")

        # Extract director and top cast
        directors = [p.person_name for p in item.people if p.role_type == "crew" and p.character_name == "Director"]
        if directors:
            parts.append(f"Director: {', '.join(directors)}")

        cast = sorted([p for p in item.people if p.role_type == "cast"], key=lambda p: p.credit_order or 999)
        top_cast = [p.person_name for p in cast[:5]]
        if top_cast:
            parts.append(f"Cast: {', '.join(top_cast)}")

        # Place title and release date at the end to prevent lexical title dominance
        title_type = "Movie" if item.content_type == "movie" else "TV Show"
        parts.append(f"Title: {item.title} ({title_type})")
        if item.release_date:
            parts.append(f"Release Date: {item.release_date}")

        return "\n".join(parts)

    def generate_text_embeddings(
        self, texts: list[str], normalize_embeddings: bool = True
    ) -> list[list[float]]:
        """
        Generates dense vector embeddings for a list of text documents.
        Returns a list of vectors (e.g., 384 dimensions for all-MiniLM-L6-v2).
        """
        if not texts:
            return []

        # encode returns a numpy array, we convert to lists of floats for psycopg
        embeddings = self._text_model.encode(
            texts, show_progress_bar=False, normalize_embeddings=normalize_embeddings
        )
        return embeddings.tolist()

    def is_vision_model_loaded(self) -> bool:
        """Returns True if the CLIP vision model is already loaded in memory."""
        return self._vision_model is not None

    # -----------------------------------------------------------------------
    # Vision embeddings
    # -----------------------------------------------------------------------

    def load_vision_model(self) -> None:
        """Loads the vision model once, even under concurrent callers."""
        if self._vision_model is not None:
            return
        with self._vision_model_lock:
            if self._vision_model is None:
                self._vision_model = SentenceTransformer(self._vision_model_name)

    def generate_poster_embeddings(
        self, images: list, normalize_embeddings: bool = True
    ) -> list[list[float]]:
        """
        Generates dense vector embeddings for a list of PIL Images using CLIP.
        Returns a list of vectors (e.g., 512 dimensions for clip-ViT-B-32).
        """
        if not images:
            return []

        self.load_vision_model()

        embeddings = self._vision_model.encode(
            images, show_progress_bar=False, normalize_embeddings=normalize_embeddings
        )
        return embeddings.tolist()
