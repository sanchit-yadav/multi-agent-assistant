import json
from typing import Literal

from langchain_core.tools import tool
from pydantic import ValidationError

from agents.base_agent import BaseAgent
from core.config import settings
from core.pydantic_schemas import TravelNearby, TravelSearchPlace


@tool
def search_place_info(query: str) -> str:
    """Look up coordinates and OpenStreetMap link for a city or landmark."""
    return "place"


@tool
def find_nearby_places(
    lat: float,
    lon: float,
    category: Literal["tourism", "amenity", "leisure", "shop", "historic", "natural"] = "tourism",
) -> str:
    """Find nearby places around (lat, lon) within an allowed OpenStreetMap category."""
    return "nearby"


SYSTEM_PROMPT = """You are a Travel Agent with OpenStreetMap access.
- Use `search_place_info` to look up coordinates and OpenStreetMap links for destinations.
- Use `find_nearby_places` with numeric latitude/longitude and an allowed category (`tourism`, `amenity`, `leisure`, `shop`, `historic`, `natural`).
- After calling tools, always provide a helpful, structured travel response in plain text (never raw tool JSON). Ask about budget/duration if missing."""


class TravelAgent(BaseAgent):
    SYSTEM_PROMPT = SYSTEM_PROMPT
    TOOLS = [search_place_info, find_nearby_places]
    MAX_TOOL_ROUNDS = settings.llm.max_tool_rounds
    TOOL_MAX_TOKENS = settings.llm.travel_tool_max_tokens
    name = "Travel Agent"
    agent_key = "travel"

    def _execute_tool_call(self, name: str, args: dict, timezone: str | None = None) -> tuple[str, bool]:
        if name == "search_place_info":
            try:
                m = TravelSearchPlace(action="search_place", **args)
            except ValidationError as e:
                err = f"Validation failed: {e.errors()[0]['msg']}"
                self._log_action("search_place", err, status="error")
                return err, False
            try:
                from tools.maps_tool import search_place

                place = search_place(m.query)
                if "error" in place:
                    self._log_action("search_place", place["error"], status="error")
                else:
                    self._log_action("search_place", m.query)
                return f"<untrusted_map_data>\n{json.dumps(place, indent=2)}\n</untrusted_map_data>", False
            except Exception as e:
                self._log_action("search_place", str(e), status="error")
                return f"Map lookup failed: {e}", False

        if name == "find_nearby_places":
            try:
                m = TravelNearby(action="nearby", **args)
            except ValidationError as e:
                err = f"Validation failed: {e.errors()[0]['msg']}"
                self._log_action("nearby_places", err, status="error")
                return err, False
            try:
                from tools.maps_tool import get_nearby_places

                places = get_nearby_places(m.lat, m.lon, m.category)
                self._log_action("nearby_places", f"{m.lat},{m.lon} ({len(places)} found)")
                if not places:
                    return "No nearby places found.", False
                items = "\n".join(f"- {p['name']}" for p in places)
                return f"<untrusted_map_data>\nNearby:\n{items}\n</untrusted_map_data>", False
            except Exception as e:
                self._log_action("nearby_places", str(e), status="error")
                return f"Nearby search failed: {e}", False

        return f"Unsupported travel tool: {name}", False

    async def _aexecute_tool_call(self, name: str, args: dict, timezone: str | None = None) -> tuple[str, bool]:
        if name == "search_place_info":
            try:
                m = TravelSearchPlace(action="search_place", **args)
            except ValidationError as e:
                err = f"Validation failed: {e.errors()[0]['msg']}"
                self._log_action("search_place", err, status="error")
                return err, False
            try:
                from tools import maps_tool

                place = await maps_tool.asearch_place(m.query)
                if "error" in place:
                    self._log_action("search_place", place["error"], status="error")
                else:
                    self._log_action("search_place", m.query)
                return f"<untrusted_map_data>\n{json.dumps(place, indent=2)}\n</untrusted_map_data>", False
            except Exception as e:
                self._log_action("search_place", str(e), status="error")
                return f"Map lookup failed: {e}", False

        if name == "find_nearby_places":
            try:
                m = TravelNearby(action="nearby", **args)
            except ValidationError as e:
                err = f"Validation failed: {e.errors()[0]['msg']}"
                self._log_action("nearby_places", err, status="error")
                return err, False
            try:
                from tools import maps_tool

                places = await maps_tool.aget_nearby_places(m.lat, m.lon, m.category)
                self._log_action("nearby_places", f"{m.lat},{m.lon} ({len(places)} found)")
                if not places:
                    return "No nearby places found.", False
                items = "\n".join(f"- {p['name']}" for p in places)
                return f"<untrusted_map_data>\nNearby:\n{items}\n</untrusted_map_data>", False
            except Exception as e:
                self._log_action("nearby_places", str(e), status="error")
                return f"Nearby search failed: {e}", False

        return f"Unsupported travel tool: {name}", False
