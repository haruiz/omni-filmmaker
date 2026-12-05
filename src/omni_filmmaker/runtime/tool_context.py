"""ADK tool adapters retrieve authority from trusted request context only."""

from google.adk.tools import ToolContext

from omni_filmmaker.application.use_cases.validate_production_execution import (
    validate_execution_identity,
)
from omni_filmmaker.runtime.execution_context import RuntimeAuthority, authority


async def validated_authority(tool_context: ToolContext) -> RuntimeAuthority | None:
    """Bind actual invocation to trusted context; None identifies standalone CLI mode."""
    current = authority.get()
    if current is None:
        return None
    invocation = tool_context.invocation_id
    validate_execution_identity(
        current.context,
        tool_context.session.app_name,
        tool_context.user_id,
        tool_context.session.id,
        invocation,
    )
    context = await current.repository.bind_invocation(current.context, invocation)
    bound = RuntimeAuthority(context, current.repository)
    authority.set(bound)
    return bound
