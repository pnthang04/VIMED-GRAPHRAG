from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")
    API_KEY: str = ""
    CORS_ORIGINS: str = ""
    MAX_UPLOAD_BYTES: int = 10 * 1024 * 1024
    OPENROUTER_API_KEY: str = ""
    OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"
    CHAT_AGENT_MODEL_NAME: str = "deepseek/deepseek-v4-flash"
    EMBEDDING_MODEL_NAME: str = "qwen/qwen3-embedding-8b"
    RERANK_MODEL_NAME: str = "qwen/qwen3-reranker-8b"
    TEMPERATURE: float = 0
    CHAT_MAX_TOKENS: int = 800
    DAILY_CHAT_LIMIT: int = 100  # questions per UTC day for the whole app; 0 means no limit
    DAILY_BUDGET_USD: float = Field(default=0.05, ge=0, allow_inf_nan=False)
    CHAT_PER_MINUTE: int = Field(default=5, ge=0)
    GRAPH_ENABLED: bool = True  # add knowledge graph facts to answers when the graph is loaded
    TAVILY_API_KEY: str = ""
    LANGSMITH_API_KEY: str = ""  # set it to send a trace of every question to LangSmith
    LANGSMITH_PROJECT: str = "vimed"
    DATABASE_URL: str = "postgresql://vimed:vimed@localhost:5432/vimed"
    HOST: str = "127.0.0.1"
    PORT: int = 8508


settings = Settings()
OPENROUTER_API_KEY = settings.OPENROUTER_API_KEY.strip()  # pasted values often end with a line break
OPENROUTER_BASE_URL = settings.OPENROUTER_BASE_URL.rstrip("/")
CHAT_AGENT_MODEL_NAME = settings.CHAT_AGENT_MODEL_NAME
EMBEDDING_MODEL_NAME = settings.EMBEDDING_MODEL_NAME
EMBEDDING_DIMENSIONS = 1536
RERANK_MODEL_NAME = settings.RERANK_MODEL_NAME
TEMPERATURE = settings.TEMPERATURE
CHAT_MAX_TOKENS = settings.CHAT_MAX_TOKENS
TAVILY_API_KEY = settings.TAVILY_API_KEY.strip()
DATABASE_URL = settings.DATABASE_URL.strip()
