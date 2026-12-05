"""Build the source-backed Google ADK / Gemini Omni talk notebook."""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

import nbformat as nbf


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "notebooks" / "google_adk_gemini_omni_movie_pipeline.ipynb"


def md(text: str):
    """Return a dedented Markdown cell."""
    return nbf.v4.new_markdown_cell(dedent(text).strip())


def code(text: str):
    """Return a dedented Python cell."""
    return nbf.v4.new_code_cell(dedent(text).strip())


cells = [
    md(
        """
        # From an idea to a short movie with Google ADK and Gemini Omni

        **A source-backed walkthrough of Omni Filmmaker**

        This notebook is designed for a technical talk. It compares two ways to orchestrate
        short-movie creation:

        1. **One pipeline stacking many function calls** — compact and easy to start, but
           failures, context drift, and expensive retries compound across the chain.
        2. **Distributed reasoning with specialist ADK agents and human checkpoints** — more
           explicit state and coordination, but better review, recovery, and control before
           expensive video generation.

        The notebook uses the repository's real planning functions, ADK agent definitions,
        structured schemas, and Gemini Omni prompt/routing helpers. Network and paid video
        calls are disabled by default.
        """
    ),
    md(
        """
        ## Goal

        By the end, you should be able to explain:

        - how a movie request becomes timed video chunks;
        - how Python functions become tools an ADK agent can call;
        - why chained video calls create continuity and reliability problems;
        - how screenwriter, storyboard, director, and cinematography responsibilities can be
          separated;
        - where human-in-the-loop approval belongs; and
        - why generation should occur only after the plan is approved.

        ### Key assumptions

        - Gemini Omni video chunks are capped at **9 seconds** by this project.
        - The demonstration is deterministic and offline; it illustrates control flow rather
          than measuring model quality.
        - Reliability numbers below are explicitly hypothetical, not production telemetry.
        """
    ),
    md(
        """
        ## Source baseline: what the repository implements today

        The current `production_workflow` root chains:

        ```text
        screenwriter_workflow  →  storyboard  →  cinematography
        ```

        The repository also contains a structured **Director** agent with per-chunk scores and
        revision feedback, but that agent is not currently wired into the root workflow. This
        notebook uses that gap as the bridge between the two approaches: first show the direct
        chain, then show a review loop that could be added before generation.

        Important source files:

        | Concern | Source |
        |---|---|
        | Root ADK workflow | `src/omni_filmmaker/agents/production_workflow/agent.py` |
        | Screenwriter + approval loop | `src/omni_filmmaker/agents/screenwriter_workflow/agent.py` |
        | Structured storyboard | `src/omni_filmmaker/agents/storyboard/agent.py` |
        | Structured director review | `src/omni_filmmaker/agents/director/agent.py` |
        | Cinematography agent | `src/omni_filmmaker/agents/cinematography/agent.py` |
        | Gemini Omni video helpers | `src/omni_filmmaker/agents/cinematography/tools.py` |
        | Duration and video assembly tools | `src/omni_filmmaker/agents/production_tools.py` |
        | Approved production bridge | `src/omni_filmmaker/runtime/generate.py` |
        """
    ),
    md("## Setup"),
    code(
        """
        from __future__ import annotations

        import inspect
        import json
        import math
        import sys
        from dataclasses import asdict, dataclass
        from pathlib import Path
        from typing import Any, Callable

        from IPython.display import HTML, Markdown, display

        # Work whether the notebook is launched from the repository root or notebooks/.
        candidate = Path.cwd().resolve()
        REPO_ROOT = candidate if (candidate / "src").is_dir() else candidate.parent
        SRC_ROOT = REPO_ROOT / "src"
        if str(SRC_ROOT) not in sys.path:
            sys.path.insert(0, str(SRC_ROOT))

        print(f"Repository: {REPO_ROOT}")
        """
    ),
    code(
        """
        from omni_filmmaker.agents.production_tools import (
            calculate_video_chunk_count,
            combine_generated_videos,
        )
        from omni_filmmaker.agents.cinematography.tools import (
            OMNI_VIDEO_MODEL,
            _build_video_prompt,
            _chunk_generation_task,
            _video_generation_config,
            generate_chunk_videos,
            generate_videos_from_session,
        )
        from omni_filmmaker.agents.screenwriter_workflow.agent import (
            request_user_approval,
            get_user_feedback,
        )

        print("Imported the repository's real planning and video-tool contracts.")
        """
    ),
    md(
        """
        ### Functions become agent tools

        ADK can expose a typed Python callable directly to an LLM agent. The function name,
        type hints, argument names, and docstring form the tool contract. Tool results should be
        JSON-serializable so they can move through session state and events.

        In this project, tools fall into three useful groups:

        - **Planning:** decode duration and determine the exact chunk count.
        - **Generation:** read an approved plan from ADK state and generate one video per chunk.
        - **Assembly:** combine chunk MP4 files into a final movie.

        The production-safe `generate_videos_from_session` path does more than call a model: it
        validates execution authority, requires persisted approval, journals paid requests, and
        verifies artifacts before assembly.
        """
    ),
    code(
        """
        def tool_contract(function: Callable[..., Any]) -> dict[str, str]:
            # Return the pieces of a Python function that matter to an agent tool.
            name = getattr(function, "__name__", getattr(function, "name", type(function).__name__))
            signature = (
                str(inspect.signature(function))
                if callable(function)
                else f"ADK {type(function).__name__}"
            )
            description = inspect.getdoc(function) or getattr(function, "description", "")
            return {
                "tool": name,
                "signature": signature,
                "purpose": description.split("\\n\\n", 1)[0],
            }


        tool_catalog = [
            tool_contract(calculate_video_chunk_count),
            tool_contract(generate_videos_from_session),
            tool_contract(generate_chunk_videos),
            tool_contract(combine_generated_videos),
        ]

        display(HTML(
            "<table><tr><th>Tool</th><th>Signature</th><th>Purpose</th></tr>" +
            "".join(
                f"<tr><td><code>{row['tool']}</code></td>"
                f"<td><code>{row['signature']}</code></td>"
                f"<td>{row['purpose']}</td></tr>"
                for row in tool_catalog
            ) + "</table>"
        ))
        """
    ),
    md(
        """
        ## Approach 1 — stack function calls in one pipeline

        The fastest prototype is a single orchestrator that carries one large context through
        every stage:

        ```mermaid
        flowchart LR
          I[Idea + duration] --> C[calculate chunks]
          C --> S[write screenplay]
          S --> B[build storyboard]
          B --> P[build chunk prompts]
          P --> V1[Gemini Omni chunk 1]
          V1 --> V2[extend chunk 2]
          V2 --> VN[extend chunk N]
          VN --> M[combine MP4s]
        ```

        This is attractive because there is one entry point and little coordination overhead.
        The downside is that a late failure can invalidate all earlier work, and each generated
        chunk depends on the accumulated state of previous chunks.
        """
    ),
    md("### 1. Turn a duration into an exact chunk plan"),
    code(
        """
        movie_brief = {
            "idea": "A tiny maintenance robot returns a lost seed to a rooftop garden.",
            "duration": "23 seconds",
            "language": "English",
            "story_mode": "narrative",
            "aspect_ratio": "16:9",
        }

        duration_plan = calculate_video_chunk_count(movie_brief["duration"])
        duration_plan
        """
    ),
    md("### 2. Create a deterministic storyboard for the offline demonstration"),
    code(
        """
        def make_demo_storyboard(brief: dict[str, str], plan: dict[str, Any]) -> list[dict[str, Any]]:
            # Create one source-compatible storyboard chunk per planned duration.
            beats = [
                (
                    "A palm-sized copper robot finds a glowing seed beside a rain gutter.",
                    "Narrator: At the edge of the sleeping city, a small keeper found one last seed.",
                    "The robot lifts the seed and turns toward the rooftop greenhouse.",
                ),
                (
                    "The robot crosses a wind-swept roof while protecting the seed in both hands.",
                    "Narrator: Wind pushed back, but the keeper carried tomorrow carefully.",
                    "The robot reaches the planter and opens its hands above dark soil.",
                ),
                (
                    "The seed enters the soil and instantly opens into a warm green sprout.",
                    "Narrator: By sunrise, the smallest act had changed the whole skyline.",
                    "Hold on the robot reflected in a dew drop beside the new sprout.",
                ),
            ]
            chunks = []
            start = 0.0
            for index in range(1, plan["chunk_count"] + 1):
                duration = min(plan["max_chunk_duration_seconds"], plan["total_duration_seconds"] - start)
                scene, script, ending = beats[index - 1]
                chunks.append({
                    "chunk_id": index,
                    "start_time_seconds": start,
                    "duration_seconds": duration,
                    "language": brief["language"],
                    "story_mode": brief["story_mode"],
                    "characters": [{"name": "The Keeper", "role": "robot gardener"}],
                    "character_reference": [{
                        "name": "The Keeper",
                        "visual_description": "palm-sized copper robot, round blue lens, canvas satchel",
                    }],
                    "scene_description": scene,
                    "opening_continuity": (
                        "Begin from the uploaded reference image."
                        if index == 1 else chunks[-1]["ending_continuity"]
                    ),
                    "completed_action": "" if index == 1 else chunks[-1]["continuation_action"],
                    "starting_state": "Preserve pose, screen direction, camera height, and amber dawn light.",
                    "continuation_action": scene,
                    "forbidden_repetition": "Do not replay the previous chunk's completed action.",
                    "script": script,
                    "ending_continuity": ending,
                    "transition_to_next": "Continue motion and sound without a hard cut.",
                })
                start += duration
            return chunks


        storyboard = make_demo_storyboard(movie_brief, duration_plan)
        [(chunk["chunk_id"], chunk["start_time_seconds"], chunk["duration_seconds"])
         for chunk in storyboard]
        """
    ),
    md("### 3. Convert each storyboard chunk into a Gemini Omni prompt"),
    code(
        """
        prompts = [_build_video_prompt(chunk, index) for index, chunk in enumerate(storyboard, 1)]
        print(f"Built {len(prompts)} prompts. First prompt length: {len(prompts[0]):,} characters")
        print("\\nFirst 700 characters:\\n")
        print(prompts[0][:700] + " …")
        """
    ),
    md(
        """
        Notice how the prompt is not merely the scene description. It carries a continuity
        contract, character identity, audio mode, duration, prohibited repetition, and the
        final-frame handoff. That extra structure is what turns a generic video request into a
        segment that can be stitched into a movie.
        """
    ),
    md("### 4. Route sequential Gemini Omni calls"),
    code(
        """
        routing = []
        for chunk_index in range(1, len(storyboard) + 1):
            task = _chunk_generation_task(chunk_index, use_extension=True)
            routing.append({
                "chunk": chunk_index,
                "task": task,
                "generation_config": _video_generation_config(task),
                "depends_on": None if chunk_index == 1 else chunk_index - 1,
            })
        print(f"Video model configured by the repository: {OMNI_VIDEO_MODEL}")
        routing
        """
    ),
    md(
        """
        The first chunk is image-to-video. Later chunks extend the preceding result when
        possible; the production code can fall back to reference-to-video using the previous
        final frame. This dependency improves motion continuity, but it also serializes the
        expensive part of the workflow.

        The underlying source uses the Gemini Interactions API with model
        `gemini-omni-1.1-flash`. The provider-call shape is:

        ```python
        interaction = client.interactions.create(
            model=OMNI_VIDEO_MODEL,
            input=[reference_image, {"type": "text", "text": chunk_prompt}],
            generation_config={"video_config": {"task": "image_to_video"}},
            store=True,
            response_format={"type": "video", "aspect_ratio": "16:9", "delivery": "uri"},
        )
        ```

        For later chunks, the input also carries the previous video or its final frame plus the
        original image reference. The notebook does not execute this call.
        """
    ),
    md("### 5. Simulate the stacked call chain and inject a failure"),
    code(
        """
        @dataclass
        class SimulatedCall:
            step: str
            status: str
            detail: str


        def fake_gemini_omni_generate(
            chunk_id: int,
            prompt: str,
            previous_video: str | None,
            fail_at: int | None = None,
        ) -> str:
            # Stand in for a paid Gemini Omni call while preserving dependencies.
            if fail_at == chunk_id:
                raise RuntimeError(f"Simulated provider timeout on chunk {chunk_id}")
            dependency = previous_video or "reference_image.png"
            return f"chunk_{chunk_id:02d}.mp4 (continued from {dependency}; prompt={len(prompt)} chars)"


        def stacked_pipeline(chunks: list[dict[str, Any]], fail_at: int | None = None) -> list[SimulatedCall]:
            # Run sequential video calls; stop as soon as one dependency fails.
            trace: list[SimulatedCall] = []
            previous_video = None
            for index, chunk in enumerate(chunks, 1):
                try:
                    prompt = _build_video_prompt(chunk, index)
                    output = fake_gemini_omni_generate(index, prompt, previous_video, fail_at)
                    trace.append(SimulatedCall(f"video chunk {index}", "success", output))
                    previous_video = f"chunk_{index:02d}.mp4"
                except RuntimeError as error:
                    trace.append(SimulatedCall(f"video chunk {index}", "failed", str(error)))
                    break
            if len(trace) == len(chunks) and all(item.status == "success" for item in trace):
                trace.append(SimulatedCall("assembly", "success", "combined_movie.mp4"))
            else:
                trace.append(SimulatedCall("assembly", "blocked", "A required chunk is missing"))
            return trace


        success_trace = stacked_pipeline(storyboard)
        failure_trace = stacked_pipeline(storyboard, fail_at=2)
        print("SUCCESSFUL RUN")
        print(*[asdict(item) for item in success_trace], sep="\\n")
        print("\\nFAILURE IN CHUNK 2")
        print(*[asdict(item) for item in failure_trace], sep="\\n")
        """
    ),
    md("### 6. Why long call chains become fragile"),
    code(
        """
        # Illustrative only: assume each external step succeeds independently 92% of the time.
        hypothetical_step_success = 0.92
        reliability_rows = []
        for external_steps in (1, 3, 5, 8, 12):
            all_succeed = hypothetical_step_success ** external_steps
            reliability_rows.append((external_steps, all_succeed, 1 - all_succeed))

        display(HTML(
            "<table><tr><th>External steps</th><th>P(all succeed)</th><th>P(at least one failure)</th></tr>" +
            "".join(
                f"<tr><td>{steps}</td><td>{success:.1%}</td><td>{failure:.1%}</td></tr>"
                for steps, success, failure in reliability_rows
            ) + "</table>"
        ))
        """
    ),
    md(
        """
        The table is a simple probability illustration—not observed Omni Filmmaker data. It
        explains the architecture pressure: even fairly reliable calls become a fragile chain
        when every downstream step requires every upstream step to succeed.

        **Typical challenges of the single stacked pipeline**

        - **Error amplification:** a weak screenplay becomes a weak storyboard, which becomes
          an expensive weak video.
        - **Context drift:** character appearance, camera direction, language, and story mode can
          subtly mutate between chunks.
        - **Serial latency:** chunk 3 cannot extend chunk 2 until chunk 2 exists.
        - **Retry ambiguity:** retrying one chunk may conflict with the following chunk's opening
          state.
        - **Observability:** one large trace makes it difficult to tell whether failure began in
          writing, planning, prompt construction, generation, delivery, or assembly.
        - **Cost exposure:** without a gate, the system can spend money generating a plan a human
          would have rejected immediately.
        """
    ),
    md(
        """
        ## Approach 2 — distribute reasoning across specialist agents

        A multi-agent design makes each reasoning boundary explicit and adds review before paid
        generation:

        ```mermaid
        flowchart LR
          H0[Human: idea + image] --> SW[Screenwriter agent]
          SW --> H1{Human approves screenplay?}
          H1 -- revise --> SW
          H1 -- yes --> SB[Storyboard agent]
          SB --> D{Director agent score ≥ 4?}
          D -- revise --> SB
          D -- approved --> H2{Human approves production?}
          H2 -- revise --> SW
          H2 -- yes --> C[Cinematography agent]
          C --> O1[Omni chunk 1]
          O1 --> ON[Sequential extensions]
          ON --> A[Verified assembly]
        ```

        The creative stages can iterate cheaply on text and structured data. The expensive,
        mostly sequential video calls occur only after machine and human review.
        """
    ),
    md("### 1. Inspect the real ADK agents"),
    code(
        """
        from omni_filmmaker.agents.screenwriter_workflow.agent import root_agent as screenwriter_workflow
        from omni_filmmaker.agents.storyboard.agent import root_agent as storyboard_agent
        from omni_filmmaker.agents.director.agent import root_agent as director_agent
        from omni_filmmaker.agents.cinematography.agent import root_agent as cinematography_agent
        from omni_filmmaker.agents.production_workflow.agent import root_agent as production_workflow


        def agent_summary(label: str, agent: Any) -> dict[str, Any]:
            return {
                "role": label,
                "name": getattr(agent, "name", type(agent).__name__),
                "model": getattr(agent, "model", "workflow / no model"),
                "output_key": getattr(agent, "output_key", None),
                "structured_output": getattr(getattr(agent, "output_schema", None), "__name__", None),
                "tools": [getattr(tool, "__name__", type(tool).__name__) for tool in getattr(agent, "tools", [])],
            }


        agent_catalog = [
            agent_summary("screenwriter workflow", screenwriter_workflow),
            agent_summary("storyboard", storyboard_agent),
            agent_summary("director", director_agent),
            agent_summary("cinematography", cinematography_agent),
        ]
        agent_catalog
        """
    ),
    md(
        """
        ### Responsibility and state contracts

        | Specialist | Reasons about | Contract passed forward |
        |---|---|---|
        | Screenwriter | story, language, mode, duration, character safety | `screenplay` in ADK state |
        | Storyboard | exact timing, chunk boundaries, continuity handoffs | structured `ProducerChunkPlan` / `producer_chunk_plan` |
        | Director | global arc, per-chunk quality, repetition, production readiness | structured `DirectorEvaluation` / `director_evaluation` |
        | Cinematography | task routing, prompt fidelity, generation, artifacts | chunk MP4s + combined movie metadata |

        The state keys are not incidental. They are typed handoff points that reduce the need
        for each agent to re-interpret a giant conversation transcript.
        """
    ),
    md("### 2. Human-in-the-loop is part of the workflow, not an afterthought"),
    code(
        """
        approval_contracts = [
            tool_contract(request_user_approval),
            tool_contract(get_user_feedback),
        ]
        approval_contracts
        """
    ),
    md(
        """
        In the repository, these are ADK workflow nodes that yield `RequestInput`. The workflow
        pauses, the user approves or supplies feedback, and execution resumes. The screenwriter
        node is marked `rerun_on_resume=True`, while the request nodes do not rerun themselves.

        Strong checkpoint placement:

        1. **After screenplay:** Does the human agree with the story, tone, language, and ending?
        2. **After director review:** Is the timed plan genuinely production-ready?
        3. **Before generation:** Does the user authorize the expensive and irreversible step?
        4. **After assembly:** Accept the result or selectively regenerate a specific chunk.
        """
    ),
    md("### 3. Simulate distributed review and revision"),
    code(
        """
        def director_review(chunks: list[dict[str, Any]]) -> dict[str, Any]:
            # Apply two source-inspired director checks to a storyboard plan.
            issues = []
            for chunk in chunks[1:]:
                if not chunk.get("forbidden_repetition"):
                    issues.append(f"Chunk {chunk['chunk_id']} lacks a repetition guard")
            if "skyline" not in chunks[-1]["script"].lower():
                issues.append("Final chunk does not land the intended skyline payoff")
            score = 5 if not issues else max(1, 5 - len(issues))
            return {
                "agent": "director",
                "score": score,
                "decision": "approved" if score >= 4 else "revise",
                "issues": issues,
            }


        def storyboard_revision(chunks: list[dict[str, Any]], review: dict[str, Any]) -> list[dict[str, Any]]:
            # Revise only the fields identified by the director.
            revised = [dict(chunk) for chunk in chunks]
            for chunk in revised[1:]:
                chunk["forbidden_repetition"] = "Do not replay the prior completed action."
            revised[-1]["script"] = (
                "Narrator: By sunrise, the smallest act had changed the whole skyline."
            )
            return revised


        draft = [dict(chunk) for chunk in storyboard]
        draft[1]["forbidden_repetition"] = ""
        draft[-1]["script"] = "Narrator: The new sprout opened."

        review_trace = []
        for iteration in range(1, 4):
            review = director_review(draft)
            review_trace.append({"iteration": iteration, **review})
            if review["decision"] == "approved":
                break
            draft = storyboard_revision(draft, review)

        review_trace
        """
    ),
    md(
        """
        The specialist loop finds problems while they are still cheap text edits. A human can
        inspect the structured issues, approve the revised plan, and only then release the
        cinematography agent. This does not remove sequential dependencies inside video
        extension; it prevents avoidable creative errors from entering that expensive chain.
        """
    ),
    md("### 4. Compare the two orchestration styles"),
    code(
        """
        comparison = [
            ("Reasoning ownership", "One orchestrator / shared context", "Specialist prompts and schemas"),
            ("Review", "Usually after generation", "Director + human before generation"),
            ("State", "Implicit variables and transcript", "Named ADK state and artifacts"),
            ("Failure recovery", "Restart or hand-edit the chain", "Retry/revise one bounded stage"),
            ("Video generation", "Sequential", "Still sequential for continuity"),
            ("Best fit", "Prototype or very short demo", "Production workflow and team ownership"),
        ]
        display(HTML(
            "<table><tr><th>Dimension</th><th>Stacked functions</th><th>Multi-agent + HITL</th></tr>" +
            "".join(f"<tr><td>{a}</td><td>{b}</td><td>{c}</td></tr>" for a, b, c in comparison) +
            "</table>"
        ))
        """
    ),
    md(
        """
        ## Production safeguards in Omni Filmmaker

        The talk demo deliberately stops before provider calls. In the actual project, the
        production bridge adds safeguards that a notebook should not bypass:

        - validates that the ADK invocation matches trusted runtime identity;
        - requires a persisted production approval;
        - plans and journals each paid chunk submission before dispatch;
        - verifies that the saved reference image has not changed;
        - validates and stores each completed chunk before submitting the next one;
        - assembles from the verified attempt manifest rather than arbitrary local files.

        This separation is a useful architecture lesson: **agents reason about what to do;
        application services authorize and record side effects.**
        """
    ),
    md(
        """
        ## Run a miniature production from brief to playable MP4

        The same rooftop-garden brief becomes a task list. The **Screenwriter** supplies the
        beats and narration, the **Storyboard** assigns timing and dependencies, the **Director**
        reviews the draft, and **Cinematography** turns the approved shot prompts into clips.
        A local editing step joins those clips and adds an audio bed.

        The lesson extends the repository's sequential production workflow with a cutaway.
        The opening and continuation belong to the same shot. The cutaway and audio bed can
        start independently. Assembly waits for all three branches.

        ```text
        Approved plan + reference ─┬─ opening → continuation ─┐
                                    ├─ independent cutaway ───┼─ ordered edit + audio → MP4
                                    └─ independent audio bed ─┘
        ```

        The media cells use Pillow, FFmpeg and FFprobe. They render local preview clips from
        the same shot inputs used to demonstrate the Gemini Omni request.
        """
    ),
    md("### Approve a revision and hand off the shot package"),
    code(
        """
        from tempfile import TemporaryDirectory

        from PIL import Image, ImageDraw, ImageFont

        # The presenter can set approved=False or edit the feedback before rerunning.
        human_review = {"approved": True, "feedback": "End on a close-up of the first leaf."}
        if not human_review["approved"] or review_trace[-1]["decision"] != "approved":
            raise ValueError("Review pending. Resolve the feedback and approve before rendering.")

        preview_workspace = TemporaryDirectory(prefix="omni-talk-")
        preview_dir = Path(preview_workspace.name)
        reference = preview_dir / "reference_image.png"
        reference_image = Image.new("RGB", (320, 180), "#203858")
        draw = ImageDraw.Draw(reference_image)
        draw.rectangle((0, 116, 319, 179), fill="#192839")
        draw.rectangle((32, 118, 67, 151), fill="#dc9a55")
        draw.ellipse((48, 125, 57, 134), fill="#94d1ed")
        draw.rectangle((210, 134, 278, 157), fill="#9a6950")
        reference_image.save(reference)

        # An editable review decision changes the final shot prompt and review caption.
        draft[-1] = {**draft[-1], "ending_continuity": human_review["feedback"]}
        shot_package = [
            {"id": "opening", "after": None, "chunk": draft[0]},
            {"id": "continuation", "after": "opening", "chunk": draft[1]},
            {"id": "cutaway", "after": None, "chunk": draft[2]},
        ]
        for index, shot in enumerate(shot_package, 1):
            shot["reference_image"] = reference
            shot["prompt"] = _build_video_prompt(shot["chunk"], index)
        for shot in shot_package:
            print(shot["id"], "| waits for", shot["after"], "|", shot["reference_image"].name)
        """
    ),
    md(
        """
        ### Wrap the model API as an ADK tool

        The model supplies a shot prompt and aspect ratio. The application binds the approved
        reference and provider client. The tool returns an interaction ID for tracking the
        provider result. The repository's full generation tool also handles delivery, validation,
        extensions and artifacts. This cell exercises the request contract with a local stub.
        See the [ADK function tool guide](https://adk.dev/tools-custom/function-tools/).
        """
    ),
    code(
        '''
        from types import SimpleNamespace

        from google.adk.agents import Agent
        from google.adk.tools import FunctionTool
        from omni_filmmaker.agents.cinematography.tools import (
            _first_chunk_interaction_input, _image_input, _omni_request_options,
        )


        def bind_image_to_video(client: Any, reference_path: Path) -> Callable[..., dict[str, str]]:
            """Bind a GenAI-compatible client and approved image path to a shot tool."""
            def submit_image_to_video(prompt: str, aspect_ratio: str) -> dict[str, str]:
                """Submit an independent shot to Gemini Omni.

                Args:
                    prompt: Approved shot description and continuity instructions.
                    aspect_ratio: Requested video shape, such as 16:9.

                Returns:
                    The provider interaction ID used to retrieve the shot result.
                """
                interaction = client.interactions.create(
                    model=OMNI_VIDEO_MODEL,
                    input=_first_chunk_interaction_input(_image_input(reference_path), prompt),
                    generation_config=_video_generation_config("image_to_video"),
                    **_omni_request_options(aspect_ratio),
                )
                return {"interaction_id": interaction.id}

            return submit_image_to_video


        def record_request(**request: Any) -> SimpleNamespace:
            """Capture the provider request and return a stand-in interaction ID."""
            recorded_requests.append(request)
            return SimpleNamespace(id="offline-shot-001")


        recorded_requests = []
        demo_client = SimpleNamespace(interactions=SimpleNamespace(create=record_request))
        submit_image_to_video = bind_image_to_video(demo_client, reference)
        shot_tool = FunctionTool(submit_image_to_video)
        demo_cinematographer = Agent(
            name="demo_cinematographer", model="gemini-flash-latest",
            instruction="Submit approved independent shots with the image-to-video tool.",
            tools=[shot_tool],
        )
        tool_result = await shot_tool.run_async(
            args={"prompt": shot_package[0]["prompt"], "aspect_ratio": movie_brief["aspect_ratio"]},
            tool_context=None,  # The offline adapter requires no injected session state.
        )
        print(demo_cinematographer.name, "→", shot_tool.name, "→", tool_result)
        print("Input modalities:", [part["type"] for part in recorded_requests[0]["input"]])
        '''
    ),
    md(
        """
        ### Generate the branches and join them in editorial order

        The continuation receives the **actual final frame** of the opening preview.
        All three video stages receive the original visual reference and their own prompt.
        The frame stands in for the prior video or interaction used by the production
        extension path. The editor gets a list of approved clip paths and the audio path.
        """
    ),
    code(
        '''
        import asyncio
        import subprocess
        from IPython.display import Video

        generation_events = []


        async def ffmpeg(*arguments: str) -> None:
            """Run FFmpeg asynchronously with the supplied command-line arguments."""
            process = await asyncio.create_subprocess_exec(
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *arguments,
                stderr=asyncio.subprocess.PIPE,
            )
            _, stderr = await process.communicate()
            if process.returncode:
                raise RuntimeError(stderr.decode().strip())


        async def render_shot(
            shot: dict[str, Any], sequence: int, previous_frame: Path | None = None,
        ) -> Path:
            """Render a shot package in editorial position, optionally from a prior frame."""
            generation_events.append(("start", shot["id"]))
            with Image.open(previous_frame or shot["reference_image"]) as source:
                frame = source.convert("RGB")
            overlay = ImageDraw.Draw(frame)
            if previous_frame is None and shot["id"] == "cutaway":
                overlay.line((244, 135, 244, 94), fill="#b4ea9a", width=3)
                overlay.ellipse((244, 91, 259, 102), fill="#b4ea9a")
            overlay.rectangle((0, 0, 319, 29), fill="#142337")
            caption = (
                shot["chunk"]["ending_continuity"] if shot["id"] == "cutaway"
                else shot["chunk"]["script"].removeprefix("Narrator: ")
            )
            overlay.text((8, 8), caption, font=ImageFont.load_default(size=8), fill="white")
            still = preview_dir / f"{shot['id']}.png"
            frame.save(still)
            clip = preview_dir / f"chunk_{sequence:03d}.mp4"
            await ffmpeg(
                "-loop", "1", "-framerate", "12", "-i", str(still),
                "-t", str(shot["chunk"]["duration_seconds"]), "-c:v", "libx264",
                "-pix_fmt", "yuv420p", str(clip),
            )
            generation_events.append(("done", shot["id"]))
            return clip


        async def render_main_shot() -> tuple[Path, Path]:
            """Render the opening, extract its final frame, then render its continuation."""
            opening = await render_shot(shot_package[0], 1)
            final_frame = preview_dir / "opening_final_frame.png"
            await ffmpeg("-sseof", "-0.1", "-i", str(opening), "-frames:v", "1", str(final_frame))
            continuation = await render_shot(shot_package[1], 2, final_frame)
            return opening, continuation


        async def render_audio() -> Path:
            """Create a quiet synthetic audio bed for the full edit duration."""
            generation_events.append(("start", "audio"))
            bed = preview_dir / "audio_bed.wav"
            duration = duration_plan["total_duration_seconds"]
            await ffmpeg(
                "-f", "lavfi", "-i", f"sine=frequency=196:duration={duration}",
                "-af", f"volume=0.08,afade=d=1,afade=t=out:st={duration - 1}:d=1", str(bed),
            )
            generation_events.append(("done", "audio"))
            return bed


        main_shots, cutaway, audio_bed = await asyncio.gather(
            render_main_shot(), render_shot(shot_package[2], 3), render_audio(),
        )
        approved_clips = [*main_shots, cutaway]
        print("Stage events:", " → ".join(f"{stage} {asset}" for stage, asset in generation_events))
        print("Edit order:", [clip.name for clip in approved_clips])
        '''
    ),
    code(
        """
        # The repo's standalone assembler reads numbered chunks from this isolated directory.
        assert sorted(preview_dir.glob("chunk_*.mp4")) == approved_clips
        silent_edit = combine_generated_videos(str(preview_dir))
        final_movie = preview_dir / "rooftop_garden.mp4"
        await ffmpeg(
            "-i", silent_edit["path"], "-i", str(audio_bed), "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy", "-c:a", "aac", "-shortest", "-movflags", "+faststart", str(final_movie),
        )
        probe = json.loads(subprocess.check_output([
            "ffprobe", "-v", "error", "-show_entries", "stream=codec_type:format=duration",
            "-of", "json", str(final_movie),
        ], text=True))
        print("Final edit:", final_movie.name, "|", probe["format"]["duration"], "seconds")
        display(Video(str(final_movie), embed=True, width=480))
        """
    ),
    md(
        """
        ## Checks

        - Duration decoding produced exactly three chunks for a 23-second movie.
        - Every chunk is at most 9 seconds.
        - The prompt builder includes identity, continuity, audio, and anti-repetition contracts.
        - The stacked simulation demonstrates downstream blocking after an upstream video failure.
        - The multi-agent simulation catches plan defects before video generation.
        - All credentialed and paid operations remain disabled.
        """
    ),
    code(
        """
        assert duration_plan["chunk_count"] == 3
        assert math.isclose(sum(chunk["duration_seconds"] for chunk in storyboard), 23.0)
        assert all(0 < chunk["duration_seconds"] <= 9 for chunk in storyboard)
        assert len(prompts) == duration_plan["chunk_count"]
        assert failure_trace[-1].status == "blocked"
        assert review_trace[-1]["decision"] == "approved"
        assert human_review["feedback"] in shot_package[-1]["prompt"]
        assert generation_events.index(("done", "opening")) < generation_events.index(("start", "continuation"))
        assert all(generation_events.index(("start", name)) < generation_events.index(("done", "opening"))
                   for name in ("cutaway", "audio"))
        assert {stream["codec_type"] for stream in probe["streams"]} == {"video", "audio"}
        assert math.isclose(float(probe["format"]["duration"]), 23, abs_tol=0.1)
        print("All offline notebook checks passed.")
        """
    ),
    md(
        """
        ## Takeaways

        1. **Function calling is the execution layer.** Typed, documented functions turn
           duration math, prompt construction, generation, and assembly into agent capabilities.
        2. **A chain is not yet a robust workflow.** As calls accumulate, failure probability,
           latency, continuity drift, and retry complexity accumulate too.
        3. **Use agents for bounded reasoning.** Screenwriter, storyboard, director, and
           cinematography roles benefit from different instructions, schemas, and temperatures.
        4. **Put humans before expensive side effects.** Review screenplay and storyboard before
           generating video; regenerate individual chunks rather than the entire movie.
        5. **Keep authority outside the LLM.** The repository's runtime validates approval,
           identity, journaling, and artifacts even when an agent requests generation.

        ### Suggested talk flow

        - Run the duration and prompt cells live.
        - Trigger the simulated chunk-2 failure and ask the audience what should be retried.
        - Show the Director finding the plan defect before generation.
        - End on the principle: **distributed reasoning makes quality review explicit; human
          approval makes autonomy accountable.**
        """
    ),
]


notebook = nbf.v4.new_notebook(
    cells=cells,
    metadata={
        "kernelspec": {
            "display_name": "Python 3 (omni-filmmaker)",
            "language": "python",
            "name": "python3",
        },
        "language_info": {"name": "python", "version": "3.11"},
    },
)

OUTPUT.parent.mkdir(parents=True, exist_ok=True)
nbf.write(notebook, OUTPUT)
print(OUTPUT)
