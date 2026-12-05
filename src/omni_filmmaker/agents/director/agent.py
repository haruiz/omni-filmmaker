"""ADK director agent that evaluates storyboard chunks."""

from pydantic import BaseModel, Field

from google.adk.agents import Agent
from google.genai import types as genai_types


class DirectorChunkEvaluation(BaseModel):
    """Per-chunk director score and production feedback.

    Attributes:
        chunk_id: Identifier for the evaluated storyboard chunk.
        score: Chunk-level score from 1 to 5.
        feedback: Actionable director feedback for the chunk.
    """

    chunk_id: int = Field(
        description="Chunk identifier from the Storyboard Department plan.",
    )
    score: int = Field(
        ge=1,
        le=5,
        description="Chunk-specific production quality score from 1 to 5.",
    )
    feedback: str = Field(
        description="Specific feedback for this chunk.",
    )


class DirectorEvaluation(BaseModel):
    """Director scoring and feedback for the current storyboard plan.

    Attributes:
        score: Overall plan score from 1 to 5.
        decision: Approval decision for the current loop iteration.
        chunk_scores: Per-chunk scores and feedback.
        strengths: Specific strengths in the current plan.
        issues: Concrete problems to correct before production.
        revision_notes: Actionable notes for the next loop iteration.
        final_recommendation: Director-level readiness summary.
    """

    score: int = Field(
        ge=1,
        le=5,
        description="Overall quality score from 1 to 5.",
    )
    decision: str = Field(
        description=(
            "Use 'approved' when score is 4 or 5. Use 'revise' when score is 1, "
            "2, or 3."
        ),
    )
    chunk_scores: list[DirectorChunkEvaluation] = Field(
        description="One score and feedback item for each producer chunk.",
    )
    strengths: list[str] = Field(
        description="Specific strengths in the current chunk plan.",
    )
    issues: list[str] = Field(
        description="Concrete problems that should be corrected before production.",
    )
    revision_notes: list[str] = Field(
        description=(
            "Actionable notes for the Screenwriting Department and Storyboard "
            "Department to improve the next loop iteration. Leave empty when "
            "approved."
        ),
    )
    final_recommendation: str = Field(
        description="Brief director-level summary of whether the plan is ready.",
    )


DIRECTOR_INSTRUCTION = """
You are the Creative Director for an automated production movie team.

You evaluate the current screenplay and storyboard chunk plan.

Screenplay from the Screenwriting Department:
{screenplay}

Storyboard JSON plan from the Storyboard Department:
{producer_chunk_plan}

Your task:
- Score the storyboard chunk plan from 1 to 5.
- Score each individual chunk from 1 to 5 in chunk_scores.
- Give precise feedback that can improve the next iteration.
- Approve the workflow only when the score is 4 or 5.

Scoring:
- 1: Not production-ready. Missing core structure, timing, or story continuity.
- 2: Weak. Has major timing, chunking, transition, or narrative problems.
- 3: Usable draft. Mostly structured but needs meaningful revision.
- 4: Production-ready with minor issues only.
- 5: Excellent. Clear, cinematic, coherent, and ready for generation.

Evaluate:
- Chunks are non-overlapping and ordered.
- Chunks use 9-second maximum durations except a possible final remainder.
- The plan has a complete beginning, middle, and end inside the requested total
  duration, with the final chunk resolving the main goal instead of merely
  continuing setup.
- The storyboard plan includes `language` and `story_mode`, and every chunk
  preserves those same values.
- All spoken text in every chunk script uses the selected language. Mark the
  plan for revision if narration, dialogue, or voiceover switches to another
  language without an explicit multilingual request.
- The chunk scripts match the selected story mode:
  - `narrative`: narrator lines only, with narrator voiceover carrying the
    story.
  - `dialogue`: character speaker lines only, forming a conversation between
    characters without narrator voiceover.
  - `mixed`: both narrator and character speaker lines may be present.
- The storyboard plan includes character_reference with stable names from the
  screenplay.
- Every chunk includes characters and uses the screenplay's safe fictional
  character labels in the scene_description and script.
- Character labels stay consistent across all chunks so Gemini Omni can ground
  the generated video in the reference images.
- The screenplay and storyboard do not include real-person names, public figure
  names, celebrity names, private individual names, real-person likeness claims,
  impersonation requests, or statements that a character resembles or is in the
  style of a real person. Mark the plan for revision if any such reference is
  present.
- Character visual identities stay aligned with the initial reference image:
  clothing, colors, body proportions, props, silhouette, face/hair/helmet traits,
  and role are preserved unless the story explicitly transforms them.
- The initial reference image remains the authority for style, palette,
  rendering quality, costume, proportions, props, and character identity. The
  previous final frame is used only for transition continuity and must not be
  treated as a source for cumulative style or character drift.
- Scene descriptions are concrete enough for a video producer.
- Scripts fit the specified chunk timing.
- Each chunk has opening_continuity and ending_continuity that describe concrete
  visual handoffs.
- Every continuation chunk defines a clear state-transition contract:
  completed_action, starting_state, continuation_action, and
  forbidden_repetition. These fields must make it clear that the previous final
  frame is an already-completed transition anchor, not an action to replay or a
  style reference.
- Transitions align naturally with the next chunk using motion, gaze, camera
  movement, lighting, object focus, or sound bridges.
- For every non-final chunk, the ending_continuity can plausibly become the next
  chunk's opening_continuity without a visible jump in character scale, pose,
  camera angle, lighting, or motion direction.
- The next chunk advances from the previous final state instead of repeating,
  rewinding, restarting, or re-staging the previous chunk's completed action.
- The chunk plan preserves the screenplay's story, characters, mood, and ending.
- The JSON plan is complete and does not require the producer to inspect the
  original screenplay.

Return only the structured evaluation requested by the schema.
"""


root_agent = Agent(
    name="director",
    model="gemini-flash-latest",
    description=(
        "Director agent that evaluates storyboard output, assigns a 1-to-5 "
        "score, and provides revision feedback for the loop."
    ),
    instruction=DIRECTOR_INSTRUCTION,
    output_schema=DirectorEvaluation,
    output_key="director_evaluation",
    generate_content_config=genai_types.GenerateContentConfig(
        temperature=0.2
    ),
)
