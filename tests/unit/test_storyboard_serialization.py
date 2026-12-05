"""Exercise storyboard timing through ADK's actual structured-response tool."""

import json
from decimal import Decimal
from types import SimpleNamespace

import pytest
from google.adk.events import Event, EventActions
from google.adk.flows.llm_flows._output_schema_processor import (
    get_structured_model_response,
)
from google.adk.tools.set_model_response_tool import SetModelResponseTool
from google.genai import types

from omni_filmmaker.agents.storyboard.agent import ProducerChunkPlan
from omni_filmmaker.domain.production.planning import validate_plan


@pytest.mark.anyio
async def test_adk_storyboard_response_preserves_decimal_timing() -> None:
    """Serialize nested and derived timing through ADK without losing fractional seconds."""
    payload = {
        "title": "A short scene",
        "total_duration_seconds": "1.250",
        "chunk_duration_seconds": "9",
        "language": "English",
        "story_mode": "narrative",
        "continuity_notes": "One shot",
        "character_reference": [],
        "chunks": [
            {
                "chunk_id": 1,
                "start_time_seconds": "0",
                "duration_seconds": "1.250",
                "characters": [],
                "story_mode": "narrative",
                "language": "English",
                "scene_description": "A leaf falls.",
                "opening_continuity": "Start from reference.",
                "script": "Autumn arrives.",
                "ending_continuity": "Leaf on the ground.",
                "transition_to_next": "Fade out.",
            }
        ],
    }
    model = ProducerChunkPlan.model_validate(payload)
    assert isinstance(model.chunks[0].duration_seconds, Decimal)
    tool = SetModelResponseTool(ProducerChunkPlan)
    result = await tool.run_async(
        args=payload, tool_context=SimpleNamespace(actions=EventActions())
    )
    event = Event(
        content=types.Content(
            parts=[
                types.Part(
                    function_response=types.FunctionResponse(
                        name="set_model_response", response=result
                    )
                )
            ]
        )
    )
    encoded = get_structured_model_response(event)
    assert encoded is not None
    decoded = json.loads(encoded)
    assert decoded["total_duration_seconds"] == "1.250"
    assert decoded["chunk_duration_seconds"] == "9"
    assert decoded["chunks"][0]["end_time_seconds"] == "1.250"
    assert validate_plan(decoded["chunks"], "1.250", "English", "narrative") == [
        Decimal("1.250")
    ]
