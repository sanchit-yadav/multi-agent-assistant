import json
from typing import Generator, Optional
from pydantic import ValidationError
from langchain_groq import ChatGroq
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import HumanMessage, SystemMessage, AIMessage
from core.config import settings
from core.logger import logger


class BaseAgent:
    SYSTEM_PROMPT: str = ""
    name:          str = "Base Agent"
    provider:      str = "Groq -> Gemini fallback"

    def __init__(self):
        self.history = []
        self._groq = ChatGroq(api_key=settings.groq_api_key, model=settings.groq_model, temperature=0.3)
        self._gemini = ChatGoogleGenerativeAI(model=settings.gemini_model, google_api_key=settings.gemini_api_key, temperature=0.3)

    def _call_llm(self, messages: list, max_tokens: int = 1024) -> tuple:
        try:
            return self._groq.invoke(messages).content.strip(), "groq"
        except Exception as e:
            logger.warning(f"{self.name} | Groq failed: {e}")
        try:
            return self._gemini.invoke(messages).content.strip(), "gemini"
        except Exception as e:
            logger.error(f"{self.name} | Gemini failed: {e}")
            return "Both providers unavailable. Please try again.", "none"

    def _stream_llm(self, messages: list) -> Generator:
        try:
            groq = ChatGroq(api_key=settings.groq_api_key, model=settings.groq_model, temperature=0.3, streaming=True)
            for chunk in groq.stream(messages):
                yield chunk.content or ""
            return
        except Exception as e:
            logger.warning(f"{self.name} | Groq stream failed: {e}")
            yield "\n\nGroq unavailable — switching to Gemini...\n\n"
        try:
            gem = ChatGoogleGenerativeAI(model=settings.gemini_model, google_api_key=settings.gemini_api_key, temperature=0.3)
            for chunk in gem.stream(messages):
                yield chunk.content or ""
        except Exception as e:
            yield f"\n\nBoth providers unavailable: {e}"

    def _build_messages(self, extra: str = None) -> list:
        msgs = [SystemMessage(content=self.SYSTEM_PROMPT)]
        for m in self.history:
            msgs.append(HumanMessage(content=m["content"]) if m["role"] == "user" else AIMessage(content=m["content"]))
        if extra:
            msgs.append(HumanMessage(content=extra))
        return msgs

    def _parse_and_validate(self, reply: str, schema_class):
        try:
            data = json.loads(reply)
            return schema_class(**data), None
        except json.JSONDecodeError:
            return None, None
        except ValidationError as e:
            return None, f"Validation failed: {e.errors()[0]['msg']}"

    def _handle_action(self, reply: str) -> Optional[str]:
        return None

    def chat(self, user_message: str) -> str:
        self.history.append({"role": "user", "content": user_message})
        reply, _ = self._call_llm(self._build_messages())
        action_result = self._handle_action(reply)
        if action_result is not None:
            reply = action_result
        self.history.append({"role": "assistant", "content": reply})
        return reply

    def chat_stream(self, user_message: str) -> Generator:
        self.history.append({"role": "user", "content": user_message})
        peek, _ = self._call_llm(self._build_messages(), max_tokens=60)
        if peek.strip().startswith("{"):
            self.history.pop()
            yield self.chat(user_message)
            return
        full_reply = ""
        for token in self._stream_llm(self._build_messages()):
            full_reply += token
            yield token
        self.history.append({"role": "assistant", "content": full_reply})

    def reset(self):
        self.history = []

    def _log_action(self, action: str, detail: str, status: str = "success"):
        logger.info(f"{self.name} | {action} | {status} | {detail[:100]}")