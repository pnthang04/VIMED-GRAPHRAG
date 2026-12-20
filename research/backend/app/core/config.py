import os
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    PROJECT_NAME: str = "ViMed GraphRAG"
    API_V1_STR: str = "/api/v1"
    
    # Paths
    BASE_DIR: str = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    DATA_DIR: str = os.path.join(BASE_DIR, "data")
    NOTEBOOKS_DIR: str = os.path.join(BASE_DIR, "notebooks")
    
    # ChromaDB
    CHROMA_PERSIST_DIRECTORY: str = os.path.join(BASE_DIR, "chroma_amg")
    
    # Model Config
    EMBEDDING_MODEL: str = "intfloat/multilingual-e5-small"
    LLM_MODEL: str = "llama-3.3-70b-versatile"

    # NLI Verification Config (Self-MedRAG)
    NLI_MODEL_NAME: str = "roberta-large-mnli"
    NLI_SENTENCE_THRESHOLD: float = 0.5
    NLI_PASSAGE_THRESHOLD: float = 0.7
    
    GROQ_API_KEY: str = ""

    class Config:
        env_file = ".env"
        extra = "ignore"

settings = Settings()
