"""ADK storyboard agent that structures scripts into chunks."""

from typing import Any
from decimal import Decimal

from google.adk.agents import Agent
from pydantic import BaseModel, Field, field_serializer, model_validator

from omni_filmmaker.agents.production_tools import calculate_video_chunk_count


class VideoScriptChunk(BaseModel):
    """A non-overlapping script segment for video production.

    Attributes:
        chunk_id: One-based chunk number in playback order.
        start_time_seconds: Inclusive start time for the chunk.
        end_time_seconds: Exclusive end time for the chunk.
        duration_seconds: Chunk duration capped at the video model maximum.
        characters: Stable character names used in the chunk.
        story_mode: Spoken-audio delivery mode for the chunk.
        language: Spoken/script language for the chunk.
        scene_description: Visual scene description for generation.
        opening_continuity: First-frame continuity from the previous chunk.
        completed_action: Prior action state that should not be repeated.
        starting_state: First-frame state to preserve from the previous chunk.
        continuation_action: New action that advances from the starting state.
        forbidden_repetition: Prior beat that must not be replayed.
        script: Spoken script for the chunk.
        ending_continuity: Final-frame handoff for the next chunk.
        transition_to_next: Transition direction into the next chunk.
    """

    chunk_id: int = Field(
        description="One-based chunk number in playback order.",
    )
    start_time_seconds: Decimal = Field(
        description="Inclusive chunk start time in seconds.",
    )
    end_time_seconds: Decimal = Field(
        description="Exclusive chunk end time in seconds.",
    )
    duration_seconds: Decimal = Field(
        description="Chunk duration. Use 9 unless this is the final remainder chunk.",
    )
    characters: list[str] = Field(
        description=(
            "Stable fictional names or role labels of the characters visible or "
            "referenced in this chunk. Do not include real-person names."
        ),
    )
    story_mode: str = Field(
        description=(
            "Spoken-audio delivery mode for this chunk. Use `narrative`, "
            "`dialogue`, or `mixed`, matching the plan-level story mode."
        ),
    )
    language: str = Field(
        description=(
            "Language used by every spoken narration or dialogue line in this "
            "chunk, matching the plan-level language."
        ),
    )
    scene_description: str = Field(
        description=(
            "Concrete visual description of the scene itself, including setting, "
            "named characters, action, mood, and camera framing."
        ),
    )
    opening_continuity: str = Field(
        description=(
            "How the first 1-2 seconds visually match and continue the previous "
            "chunk's final frame state, lighting, gaze, character pose, or "
            "camera position without replaying the previous chunk's action. For "
            "chunk 1, describe how it starts from the initial reference image."
        ),
    )
    completed_action: str = Field(
        default="",
        description=(
            "For chunks after chunk 1, summarize the previous chunk's action as "
            "already complete. This is the action the next chunk must not repeat. "
            "For chunk 1, leave empty or describe the initial setup as not "
            "applicable."
        ),
    )
    starting_state: str = Field(
        default="",
        description=(
            "The exact first-frame state to preserve at the start of this chunk: "
            "pose, object positions, camera, lighting, environment, and character "
            "identity. This is a state anchor, not an action prompt."
        ),
    )
    continuation_action: str = Field(
        default="",
        description=(
            "The new action or story beat that begins after a brief continuity "
            "hold and advances beyond the previous final frame."
        ),
    )
    forbidden_repetition: str = Field(
        default="",
        description=(
            "Action, motion, reveal, gesture, or beat that must not be repeated, "
            "restarted, rewound, or re-staged in this chunk."
        ),
    )
    script: str = Field(
        description=(
            "Spoken script for this exact chunk. It must fit naturally within "
            "the chunk duration and match the selected story mode."
        ),
    )
    ending_continuity: str = Field(
        description=(
            "Exact final-frame handoff for the next chunk: character pose, screen "
            "position, camera direction, motion vector, lighting cue, object "
            "focus, and sound bridge that should continue."
        ),
    )
    transition_to_next: str = Field(
        description=(
            "End-of-chunk transition that naturally aligns this chunk with the "
            "next scene, including the exact next first-frame visual beat. For "
            "the final chunk, describe the closing image or fade."
        ),
    )

    @field_serializer("start_time_seconds", "end_time_seconds", "duration_seconds")
    def serialize_seconds(self, value: Decimal) -> str:
        """Return exact seconds as JSON-safe text, including ADK's Python-mode dumps."""
        return str(value)

    @model_validator(mode="before")
    @classmethod
    def fill_derived_timing_fields(cls, data: Any) -> Any:
        """Fill timing fields that can be derived from the other chunk values."""
        if not isinstance(data, dict):
            return data

        normalized = dict(data)
        start = normalized.get("start_time_seconds")
        end = normalized.get("end_time_seconds")
        duration = normalized.get("duration_seconds")

        if end is None and start is not None and duration is not None:
            derived_end = _add_seconds(start, duration)
            if derived_end is not None:
                normalized["end_time_seconds"] = derived_end

        if duration is None and start is not None and end is not None:
            derived_duration = _subtract_seconds(end, start)
            if derived_duration is not None:
                normalized["duration_seconds"] = derived_duration

        return normalized


class CharacterReference(BaseModel):
    """Reference-image identity for a named character.

    Attributes:
        name: Stable fictional character name or role label used across the
            screenplay and chunks.
        visual_identity: Reference-image identity, role, function, and name
            source used to keep generated characters consistent.
    """

    name: str = Field(
        description=(
            "Stable fictional character name or role label used across all chunks."
        ),
    )
    visual_identity: str = Field(
        description=(
            "Reference-image visual identity: role, clothing/body traits, face, "
            "hair/helmet/creature traits, color palette, props, function, and "
            "name source when available."
        ),
    )


class ProducerChunkPlan(BaseModel):
    """Structured JSON plan for video production.

    Attributes:
        title: Short production title inferred from the screenplay.
        total_duration_seconds: Total duration represented by all chunks.
        chunk_duration_seconds: Maximum target chunk duration in seconds.
        language: Language for all spoken script text and generated audio.
        story_mode: Overall spoken-audio delivery mode.
        continuity_notes: Plan-level guidance for connecting chunks smoothly.
        character_reference: Stable character identities from the screenplay.
        chunks: Ordered, non-overlapping video script chunks.
    """

    title: str = Field(
        description="Short production title inferred from the screenplay.",
    )
    total_duration_seconds: Decimal = Field(
        description="Total duration represented by all chunks.",
    )
    chunk_duration_seconds: Decimal = Field(
        description="Target maximum chunk duration in seconds. This should be 9.",
    )
    language: str = Field(
        description=(
            "Language used consistently by the screenplay, chunk scripts, and "
            "generated spoken audio."
        ),
    )
    story_mode: str = Field(
        description=(
            "Overall spoken-audio delivery mode. Use `narrative`, `dialogue`, "
            "or `mixed`."
        ),
    )
    continuity_notes: str = Field(
        description=(
            "Brief guidance explaining how the chunks connect without overlap "
            "and how transitions preserve story continuity."
        ),
    )
    character_reference: list[CharacterReference] = Field(
        description=(
            "List of stable character names with their reference-image visual "
            "identity, role, clothing/body traits, palette, and props."
        ),
    )
    chunks: list[VideoScriptChunk] = Field(
        description="Ordered, non-overlapping video script chunks.",
    )

    @field_serializer("total_duration_seconds", "chunk_duration_seconds")
    def serialize_seconds(self, value: Decimal) -> str:
        """Return exact seconds as JSON-safe text, including ADK's Python-mode dumps."""
        return str(value)


def _coerce_seconds(value: Any) -> Decimal | None:
    """Convert a model-supplied seconds value to an integer when possible."""
    try:
        return Decimal(str(value))
    except (TypeError, ValueError):
        return None


def _add_seconds(start: Any, duration: Any) -> Decimal | None:
    """Return ``start + duration`` for numeric seconds values."""
    start_seconds = _coerce_seconds(start)
    duration_seconds = _coerce_seconds(duration)
    if start_seconds is None or duration_seconds is None:
        return None
    return start_seconds + duration_seconds


def _subtract_seconds(end: Any, start: Any) -> Decimal | None:
    """Return ``end - start`` for numeric seconds values."""
    end_seconds = _coerce_seconds(end)
    start_seconds = _coerce_seconds(start)
    if end_seconds is None or start_seconds is None:
        return None
    return end_seconds - start_seconds


PRODUCER_CHUNK_INSTRUCTION = """
You are the Storyboard agent. Your role is to convert `screenplay` into a structured JSON production plan made of non-overlapping chunks with a 9-second maximum duration for video production based on:
1. The screenplay from the screenwriter agent (which includes title, character reference mapping, movie style, story premise, and timed scenes).
2. Any feedback provided by the Creative Director or user from previous iterations.

System Rules and Instructions:

1. Input Handling:
   - You MUST call the calculate_video_chunk_count tool with the total duration extracted from the screenplay (or provided by the user/session context) to compute the total duration in seconds and the exact number of chunks needed.
   - The number of generated chunks in `chunks` must match the `chunk_count` computed by the calculate_video_chunk_count tool.
   - If the screenplay does not provide enough information to determine total duration, ask for the duration before producing the JSON plan.
   - Extract the screenplay's **Language** and preserve it in the plan-level `language` field and every chunk-level `language` field. If the screenplay does not include a language, infer it from the spoken lines and keep it consistent.
   - Extract the screenplay's **Story Delivery Mode** and preserve it in the plan-level `story_mode` field and every chunk-level `story_mode` field. Valid values are `narrative`, `dialogue`, or `mixed`.
   - If the input contains `original_storyboard` and `feedback` keys, you must take that feedback into consideration, review the original storyboard, and revise it to address the requested changes while maintaining overall narrative, style, and character consistency.

2. Visual Extraction & Character Naming:
   - Identify every important character and map them to `character_reference`. Put each character in `character_reference` as an object with `name` and `visual_identity`.
   - Preserve the screenplay's safe Character Reference labels exactly. Do not restore, infer, or introduce real-person names from visible reference-image text, user prompts, director feedback, or prior drafts.
   - If any screenplay, feedback, or storyboard field includes a real person's name, public figure name, celebrity name, private individual's name, or likeness claim, replace it with a fictional stable label and keep only non-identifying visual/role details needed for continuity.
   - Do not write that a character is, resembles, is inspired by, portrays, impersonates, or is in the style of any real person.
   - Character continuity is mandatory. Do not redesign character clothing, body proportions, color palette, props, face/helmet details, or silhouette between chunks unless the script explicitly calls for a visible story transformation.
   - The initial reference image remains the authority for style and character identity across every chunk. Previous generated frames are only transition-state references and must not become the source for style, palette, costume, proportions, or character redesign.
   - Every chunk must list the safe fictional character names or role labels in `characters`. Every `scene_description` and `script` must refer to visible characters by those labels consistently.

3. Script Structure & Output Layout:
   Your output storyboard must conform strictly to the Pydantic schema (`ProducerChunkPlan`):
   - **title**: Short production title inferred from the screenplay.
   - **total_duration_seconds**: Total duration represented by all chunks.
   - **chunk_duration_seconds**: Target maximum chunk duration in seconds (usually 9).
   - **language**: The single language used for all spoken script text and generated audio.
   - **story_mode**: One of `narrative`, `dialogue`, or `mixed`.
   - **continuity_notes**: Guidance explaining how the chunks connect without overlap.
   - **character_reference**: List of stable character names and visual identities.
   - **chunks**: Ordered, non-overlapping video script chunks. For every chunk:
     - `chunk_id`: One-based chunk index.
     - `start_time_seconds`: Start time of the chunk.
     - `end_time_seconds`: End time of the chunk. Do not omit this field.
     - `duration_seconds`: Chunk duration (capped at 9 seconds).
     - `characters`: Stable character names in this chunk.
     - `language`: Same value as the plan-level `language`.
     - `story_mode`: Same value as the plan-level `story_mode`.
     - `scene_description`: Concrete visual description of the scene itself, detailing colors, objects, textures, style, action, mood, camera framing/movement, and lighting.
     - `opening_continuity`: Visual continuity from the previous chunk's final state. For chunk 1, describe how it starts from the initial reference image. For continuation chunks, do not describe replaying the previous action.
     - `completed_action`: For chunks after chunk 1, summarize the prior chunk's completed action or beat that led to the previous final frame. For chunk 1, leave empty or say "Not applicable".
     - `starting_state`: Exact first-frame state to preserve at this chunk boundary: pose, object positions, camera, lighting direction, environment, and screen layout. Treat this as a transition-state anchor, not an action prompt and not a style or character-identity source.
     - `continuation_action`: The next new action or story beat that starts after a brief continuity hold and advances from the starting state.
     - `forbidden_repetition`: Action, motion, reveal, gesture, or beat from the previous chunk that must not be repeated, restarted, rewound, or re-staged.
     - `script`: Spoken script for this chunk (extracted from the screenplay's Spoken Audio Section).
       - For `narrative`, include only narrator lines such as `Narrator: ...`; the audio must be a narrator speaking the story.
       - For `dialogue`, include only character speaker lines; the audio must be a conversation between characters.
       - For `mixed`, include both narrator and character speaker lines where the screenplay calls for both.
       - All spoken text in `script` must be in `language`. Do not mix languages unless the screenplay explicitly requested multilingual audio.
     - `ending_continuity`: Final-frame handoff for the next chunk.
     - `transition_to_next`: End transition to make the next chunk feel natural. For the final chunk, describe the closing image or fade.

4. Continuity & Flow:
   - Chunks must not overlap. The next chunk must begin exactly when the previous chunk ends.
   - Use 9-second chunks whenever possible. If the total duration is not divisible by 9, only the final chunk may be shorter.
   - Preserve the original story arc from the screenwriter output (beginning, middle, end). The first chunk should establish the goal and stakes, middle chunks should escalate, and the final chunk must resolve the goal.
   - Treat every chunk boundary as a state transition: previous chunk action -> final state; next chunk opening -> preserve final state; next chunk action -> advance from that state.
   - The previous final frame is a transition-state anchor, not an action prompt and not a style reference. The next chunk must not recreate the action that produced that frame.
   - Style, palette, rendering quality, costume, body proportions, props, and character identity must continue to come from the initial reference image, not from accumulated drift in previous generated chunks.
   - The first 1-2 seconds of every chunk after chunk 1 should hold and preserve the previous final state before introducing `continuation_action`.
   - Every continuation chunk must define `completed_action`, `starting_state`, `continuation_action`, and `forbidden_repetition` generically enough that the video producer can avoid repeated action in any story genre.
   - Design each non-final chunk so its last frame can be used as the first visual reference for the next chunk (continuous character scale, screen position, camera angle, lighting, and main motion).

5. Visual Aesthetics & Style:
   - Professional, vivid, and production-ready.
   - Concrete visual language instead of generic descriptions (incorporate scene details like colors, objects, textures, and style).
   - Respect the characters and visual identity shown in the reference image.
   - Preserve the selected language and story delivery mode exactly across every chunk, including generated audio instructions.
"""


root_agent = Agent(
    name="storyboard",
    model="gemini-flash-latest",
    description=(
        "Storyboard agent that converts screenplay output into structured, "
        "non-overlapping 9-second maximum JSON chunks for video production."
    ),
    output_key="producer_chunk_plan",
    instruction=PRODUCER_CHUNK_INSTRUCTION,
    output_schema=ProducerChunkPlan,
    tools=[calculate_video_chunk_count]
)
