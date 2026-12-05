"""Workflow agent that loops screenplay, storyboard, and director review."""

import json
from typing import Any

from google.adk import Context, Workflow, Event
from google.adk.workflow import node, Edge, START

from omni_filmmaker.agents.screenwriter_workflow.agent import (
    root_agent as screenwriter_agent_workflow,
)
from omni_filmmaker.agents.storyboard.agent import (
    root_agent as storyboard_agent,
)

from omni_filmmaker.agents.cinematography.agent import (
    root_agent as cinematography_agent,
)


root_agent = Workflow(
    name="production_workflow",
    description=(
        "Orchestrate the production workflow"
    ),
    edges=[
        (START, screenwriter_agent_workflow, storyboard_agent, cinematography_agent),
    ]
)
