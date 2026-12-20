from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DUT_", env_file=".env", extra="ignore")
    database_url: str = "postgresql+psycopg://dutlearn:dutlearn@127.0.0.1:5433/dutlearn"
    data_dir: Path = Path("../../data")
    session_ttl_hours: int = Field(default=12, gt=0)
    cookie_secure: bool = False
    password_hash_concurrency: int = Field(default=2, gt=0)
    password_hash_wait_s: float = Field(default=5, gt=0, allow_inf_nan=False)
    # Dev/demo default only; set DUT_SEED_PASSWORD on any machine others can reach.
    seed_password: str = "dutlearn-dev"  # noqa: S105
    # "ollama" (default, local model used for all experiments) or "openai":
    # any OpenAI-compatible chat API, used only for the hosted demo.
    llm_provider: Literal["ollama", "openai"] = "ollama"
    llm_api_key: SecretStr | None = None
    llm_base_url: str = "http://127.0.0.1:11434"
    llm_model: str = "qwen2.5:7b-instruct"
    llm_timeout_s: float = 90
    llm_num_ctx: int = Field(default=4096, gt=0)
    llm_max_tokens: int = Field(default=512, gt=0)
    prompt_chars_per_token: float = Field(default=2.5, gt=0, allow_inf_nan=False)
    prompt_template_overhead: int = Field(default=64, ge=0)
    prompt_safety_margin: float = Field(default=0.15, ge=0, allow_inf_nan=False)
    llm_keep_alive: str = "30m"
    llm_queue_wait_s: float = Field(default=30, gt=0)
    embed_model: str = "intfloat/multilingual-e5-small"
    retriever: Literal["dense", "hybrid"] = "dense"
    # RG1: retrieve with the outline-header embedding and BM25 text (chunks.embedding_ctx).
    chunk_context: bool = False
    top_k: int = 5
    # T14c locks calibrated scores on the dev set; zero is uncalibrated.
    min_score_dense: float = 0.0
    min_score_hybrid: float = 0.0
    # RG1: the outline header shifts cosines, so +ctx configurations calibrate their own;
    # unset, they fall back to the plain dense/hybrid threshold (never silently to 0).
    min_score_dense_ctx: float | None = None
    min_score_hybrid_ctx: float | None = None
    prefer_material_bonus: float = Field(default=0.02, ge=0, allow_inf_nan=False)
    prefer_page_bonus: float = Field(default=0.01, ge=0, allow_inf_nan=False)
    # RG2: optional cross-encoder reranking of the already-scoped candidates.
    reranker: Literal["none", "bge"] = "none"
    rerank_model: str = "BAAI/bge-reranker-v2-m3"
    rerank_candidates: int = Field(default=10, gt=0)
    rerank_max_length: int = Field(default=1024, gt=0)
    rerank_batch: int = Field(default=8, gt=0)
    # Gate threshold on the sigmoid rerank score when the reranker is on (T14c calibrates).
    min_score_rerank: float = Field(default=0.0, allow_inf_nan=False)


@lru_cache
def get_settings() -> Settings:
    return Settings()
