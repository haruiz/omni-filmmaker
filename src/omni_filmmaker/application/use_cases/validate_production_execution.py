"""Match actual runtime identity against server-issued immutable execution authority."""

from omni_filmmaker.domain.production.entities import ExecutionContext


def validate_execution_identity(
    context: ExecutionContext, app: str, owner: str, session: str, invocation: str
) -> None:
    """Reject mismatched tools before a repository can bind or authorize any effects."""
    if (
        app != "production_workflow"
        or owner != str(context.owner_id)
        or session != context.session_id
        or not invocation
        or context.invocation_id not in {None, invocation}
    ):
        raise ValueError("Runtime identity does not match trusted execution")
