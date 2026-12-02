import json
from collections.abc import Generator

from agents.base_agent import BaseAgent
from core.pydantic_schemas import TravelNearby, TravelSearchPlace

SYSTEM_PROMPT = """You are a Travel Agent with OpenStreetMap access.
SEARCH: {"action":"search_place","query":"place name, country"}
NEARBY: {"action":"nearby","lat":26.9,"lon":75.8,"category":"tourism"}
For advice reply as text. Ask about budget/duration if missing."""


class TravelAgent(BaseAgent):
    SYSTEM_PROMPT = SYSTEM_PROMPT
    name = "Travel Agent"
    agent_key = "travel"

    def _run_map_tool(self, reply: str) -> str | None:
        m, _ = self._parse_and_validate(reply, TravelSearchPlace)
        if m:
            try:
                from tools.maps_tool import search_place
                place = search_place(m.query)
                if "error" in place:
                    self._log_action("search_place", place["error"], status="error")
                else:
                    self._log_action("search_place", m.query)
                return f"<untrusted_map_data>\n{json.dumps(place, indent=2)}\n</untrusted_map_data>"
            except Exception as e:
                self._log_action("search_place", str(e), status="error")
                return f"Map lookup failed: {e}"

        m, _ = self._parse_and_validate(reply, TravelNearby)
        if m:
            try:
                from tools.maps_tool import get_nearby_places
                places = get_nearby_places(m.lat, m.lon, m.category)
                self._log_action("nearby_places", f"{m.lat},{m.lon} ({len(places)} found)")
                if not places:
                    return "No nearby places found."
                items = "\n".join([f"- {p['name']}" for p in places])
                return f"<untrusted_map_data>\nNearby:\n{items}\n</untrusted_map_data>"
            except Exception as e:
                self._log_action("nearby_places", str(e), status="error")
                return f"Nearby search failed: {e}"
        return None

    def chat(self, user_message: str, semantic_context: str = "") -> str:
        self.history.append({"role": "user", "content": user_message})
        peek, _ = self._call_llm(self._build_messages(semantic_context=semantic_context), max_tokens=60)
        tool_result = self._run_map_tool(peek)
        if tool_result:
            self.history.append({"role": "assistant", "content": peek})
            self.history.append({"role": "user", "content": tool_result})
        reply, _ = self._call_llm(self._build_messages(semantic_context=semantic_context))
        self.history.append({"role": "assistant", "content": reply})
        return reply

    def chat_stream(self, user_message: str, semantic_context: str = "") -> Generator:
        self.history.append({"role": "user", "content": user_message})
        peek, _ = self._call_llm(self._build_messages(semantic_context=semantic_context), max_tokens=60)
        tool_result = self._run_map_tool(peek)
        if tool_result:
            yield "Looking up location...\n\n"
            self.history.append({"role": "assistant", "content": peek})
            self.history.append({"role": "user", "content": tool_result})
        full_reply = ""
        for token in self._stream_llm(self._build_messages(semantic_context=semantic_context)):
            full_reply += token
            yield token
        self.history.append({"role": "assistant", "content": full_reply})

    def _handle_action(self, reply: str) -> str | None:
        return None
