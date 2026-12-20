"""Archived single-provider LLM interface for experimental code."""
from langchain_groq import ChatGroq
from research.backend.app.core.config import settings


class LLMService:
    def __init__(self):
        self.llm = None

    def get_llm(self):
        if self.llm is None and settings.GROQ_API_KEY:
            self.llm = ChatGroq(
                temperature=0.0,
                model_name=settings.LLM_MODEL,
                api_key=settings.GROQ_API_KEY,
            )
        return self.llm

    def execute_chain(self, chain_factory, input_data, max_retries=3):
        llm = self.get_llm()
        if llm is None:
            raise RuntimeError("GROQ_API_KEY is required for this experiment")
        return chain_factory(llm).invoke(input_data)


llm_service = LLMService()
