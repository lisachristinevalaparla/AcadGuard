"""Application configuration using Pydantic Settings with safe dev defaults."""

from pathlib import Path
import os
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = (BASE_DIR / "data").resolve()
SQLITE_DB_PATH = (DATA_DIR / "acadguard.db").resolve()


class Settings(BaseSettings):
    """Centralized configuration for AcadGuard AI backend."""

    model_config = SettingsConfigDict(
        env_prefix="ACADGUARD_",
        env_file=str((BASE_DIR / ".env").resolve()),
        extra="ignore",
    )

    APP_NAME: str = "AcadGuard AI"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False
    COLLEGE_NAME: str = "AcadGuard Institute of Technology"
    COLLEGE_SUBTITLE: str = "Office of the Controller of Examinations"

    # Security & JWT
    SECRET_KEY: str = "acadguard-dev-secret-change-in-production"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480

    # Database
    SQLITE_DB_PATH: Path = SQLITE_DB_PATH
    DATABASE_URL: str = f"sqlite:///{SQLITE_DB_PATH.as_posix()}"

    # Data paths (all absolute, derived from backend/)
    DATA_DIR: Path = DATA_DIR
    SYNONYMS_PATH: Path = (DATA_DIR / "synonyms.json").resolve()
    HYPE_CACHE_PATH: Path = (DATA_DIR / "hype_cache.json").resolve()
    VERIFIED_FAQ_PATH: Path = (DATA_DIR / "verified_faq.json").resolve()
    PDFS_DIR: Path = (DATA_DIR / "raw_pdfs").resolve()
    USER_UPLOADS_DIR: Path = (DATA_DIR / "user_uploads").resolve()
    GENERATED_DIR: Path = (DATA_DIR / "generated").resolve()
    GENERATED_TTL_HOURS: int = 24
    CHROMA_DIR: Path = (DATA_DIR / "chroma_db").resolve()
    COHORT_REGISTRY_PATH: Path = (DATA_DIR / "cohort_registry.json").resolve()
    SUPERSESSION_MAP_PATH: Path = (DATA_DIR / "supersession_map.json").resolve()
    EVAL_DATASET_PATH: Path = (DATA_DIR / "eval_dataset.json").resolve()

    # Embeddings & Vector Store
    EMBEDDING_MODEL_NAME: str = "BAAI/bge-small-en-v1.5"
    CHROMA_COLLECTION_NAME: str = "acadguard_clauses"
    HYPE_COLLECTION_NAME: str = "acadguard_hype"
    CHROMA_DISTANCE_METRIC: str = "cosine"
    CHUNKING_STRATEGY: str = "legacy"
    # Locked RET-5 production config: hybrid (dense + per-reg BM25 + RRF, synonyms, follow-up, no reranker)
    RETRIEVAL_MODE: str = "hybrid"
    USE_APPLIES_TO_PREFERENCE: bool = False
    RRF_K: int = 60
    RERANKER_MODEL: str = "none"
    RERANKER_TOP_K_IN: int = 10
    ABSTENTION_ENABLED: bool = False
    ABSTENTION_RERANK_THRESHOLD: float = 0.0
    ABSTENTION_TERM_COVERAGE_THRESHOLD: float = 0.25
    ENABLE_SYNTHETIC_DEMO: bool = False
    VERIFIED_FAQ_THRESHOLD: float = 0.86
    USER_DOCS_COLLECTION_NAME: str = "user_docs"
    USER_UPLOAD_MAX_BYTES: int = 10 * 1024 * 1024
    USER_UPLOAD_MAX_FILES_PER_SESSION: int = 5
    USER_UPLOAD_TTL_DAYS: int = 7
    TOP_K_RETRIEVAL: int = 3
    CHUNK_CHAR_BUDGET: int = 320
    RETRIEVAL_CACHE_TTL_SECONDS: float = 120.0

    # Ollama Local LLM
    OLLAMA_HOST: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "qwen2.5:1.5b"
    OLLAMA_KEEP_ALIVE: str = "60m"
    CODE_MODEL: str = "qwen2.5:1.5b"
    CODE_MODEL_KEEP_ALIVE: str = "2m"
    OLLAMA_NUM_CTX: int = 1024
    OLLAMA_NUM_PREDICT: int = 220
    OLLAMA_TEMPERATURE: float = 0.2
    OLLAMA_NUM_THREAD: int = max((os.cpu_count() or 4) - 2, 2)
    OLLAMA_CONNECT_TIMEOUT: float = 5.0
    OLLAMA_FIRST_TOKEN_TIMEOUT: float = 45.0
    OLLAMA_TOTAL_TIMEOUT: float = 90.0
    OLLAMA_TIMEOUT_SECONDS: float = 90.0

    # CORS
    CORS_ORIGINS: List[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]


settings = Settings()
