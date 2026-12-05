"""Deterministic approval workflow; never calls a model or media provider."""

from collections.abc import Generator
from typing import Any

from google.adk import Context, Workflow
from google.adk.events import RequestInput
from google.adk.workflow import START, node


@node(rerun_on_resume=False)
def approval(ctx: Context, node_input: Any) -> Generator[RequestInput, Any, None]:
    """Yield a screenplay review interrupt for the supplied fixture screenplay."""
    yield RequestInput(message=f"Approve screenplay: {node_input}")


@node(rerun_on_resume=False)
def feedback(ctx: Context) -> Generator[RequestInput, Any, None]:
    """Yield a revision-notes interrupt without generating media."""
    yield RequestInput(message="Revision notes")


@node(rerun_on_resume=True)
async def prepare(ctx: Context, node_input: Any) -> str:
    """Preserve supplied image/brief and request explicit approval before completion."""
    ctx.state["fixture_input"] = str(node_input)
    decision = await ctx.run_node(approval, "Fixture screenplay")
    if str(decision).lower() != "yes":
        notes = await ctx.run_node(feedback)
        ctx.state["fixture_feedback"] = str(notes)
        decision = await ctx.run_node(approval, "Revised fixture screenplay")
    if str(decision).lower() != "yes":
        raise ValueError("Fixture requires explicit approval")
    ctx.state["fixture_approved"] = True
    return "Approved fixture; no media generated"


root_agent = Workflow(name="controlled", edges=[(START, prepare)])
