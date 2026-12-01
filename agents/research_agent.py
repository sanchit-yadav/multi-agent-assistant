import asyncio
from typing import Generator, Optional
from agents.base_agent import BaseAgent
from langchain_core.messages import HumanMessage
from core.logger import logger

SYSTEM_PROMPT = """You are a Research Agent with live web search. Provide structured,
cited answers using the search results provided. Use bullet points and sections."""

class ResearchAgent(BaseAgent):
    SYSTEM_PROMPT = SYSTEM_PROMPT
    name = "Research Agent"

    def _get_search_context(self, query: str) -> str:
        try:
            from tools.search_tool import search
            results = search(query, 5)
            return "\n\n".join([f"Source {i+1}: {r['title']}\nURL: {r['url']}\n{r['content']}" for i,r in enumerate(results)])
        except Exception as e:
            logger.warning(f"Search failed: {e}")
            return ""

    def chat(self, user_message: str) -> str:
        context = self._get_search_context(user_message)
        enriched = f"Question: {user_message}\n\nSearch results:\n{context}\n\nAnswer with sources." if context else user_message
        self.history.append({"role": "user", "content": user_message})
        messages = self._build_messages()
        messages[-1] = HumanMessage(content=enriched)
        reply, _ = self._call_llm(messages)
        self.history.append({"role": "assistant", "content": reply})
        return reply

    def chat_stream(self, user_message: str) -> Generator:
        context = self._get_search_context(user_message)
        enriched = f"Question: {user_message}\n\nSearch results:\n{context}\n\nAnswer with sources." if context else user_message
        self.history.append({"role": "user", "content": enriched})
        full_reply = ""
        for token in self._stream_llm(self._build_messages()):
            full_reply += token
            yield token
        self.history.append({"role": "assistant", "content": full_reply})

    def _handle_action(self, reply: str) -> Optional[str]:
        return None