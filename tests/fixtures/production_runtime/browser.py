"""Controlled browser runtime: real queue/approval/database, no paid provider calls."""

from collections.abc import AsyncIterator
from decimal import Decimal
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncEngine

from omni_filmmaker.application.ports.production_artifacts import ProductionArtifact
from omni_filmmaker.application.ports.production_media import ProbedMedia
from omni_filmmaker.application.ports.production_runtime import RuntimeEvent
from omni_filmmaker.domain.production.entities import ExecutionContext
from omni_filmmaker.infrastructure.persistence.repositories.production_lifecycle import (
    now_utc,
)
from omni_filmmaker.infrastructure.persistence.repositories.production_results import (
    ProductionResults,
)
from omni_filmmaker.infrastructure.providers.adk_runtime import ADKRuntime


def browser_runtime(engine: AsyncEngine) -> type[ADKRuntime]:
    """Bind a deterministic HTTP-transport substitute to the isolated browser database."""
    repo=ProductionResults(engine)

    class BrowserRuntime(ADKRuntime):
        """Replace only the paid runtime while exercising real application control flow."""

        async def ready(self) -> None:
            """Controlled availability."""

        async def session(self, owner: str, identifier: str) -> None:
            """Session identity persistence is covered by the real ADK restart fixture."""

        async def run(self, context: ExecutionContext, payload: dict) -> AsyncIterator[RuntimeEvent]:
            """Expose initial review, rejection/feedback, and approval-only finalization."""
            context=await repo.claim_dispatch(context.dispatch_id,self.digest(payload),now_utc())
            invocation=context.invocation_id or "fixture-"+str(context.attempt_id)
            yield RuntimeEvent(str(uuid4()),invocation,"screenplay")
            context=await repo.bind_invocation(context,invocation)
            part=payload["newMessage"]["parts"][0]
            answer=(part.get("functionResponse") or {}).get("response",{}).get("result")
            if answer != "yes":
                if answer == "no":
                    yield RuntimeEvent(str(uuid4()),invocation,"feedback",str(uuid4()),"Describe the changes.")
                else:
                    yield RuntimeEvent(str(uuid4()),invocation,"review",str(uuid4()),"A saved screenplay" if answer is None else f"Revised screenplay: {answer}")
                return
            await repo.require_approval(context)
            inputs=await repo.execution_inputs(context)
            duration=Decimal(inputs["snapshot"]["duration_text"])
            chunk=(await repo.plan(context,[duration]))[0]
            root=f"{inputs['prefix']}productions/{context.attempt_id}/"
            media=ProbedMedia(duration,30,1,True,True)
            for kind,filename,target in [("chunk",f"chunks/{chunk}.mp4",chunk),("movie","movie.mp4",None),("manifest","manifest.json",None)]:
                await repo.asset(context,ProductionArtifact(inputs["bucket"],root+filename,1,"controlled",100,"application/json" if kind=="manifest" else "video/mp4"),None if kind=="manifest" else media,kind,target)
            await repo.finalize(context)
            yield RuntimeEvent(str(uuid4()),invocation,"progress")

    return BrowserRuntime
