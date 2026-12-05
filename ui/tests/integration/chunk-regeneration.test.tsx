import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ChunkInspector } from "@/features/production/components/ChunkInspector";
import { regenerateChunk, saveChunkScript } from "@/features/production/services/production";
import type { TimelineChunk } from "@/features/production/models/timeline";

vi.mock("@/features/production/services/production", () => ({
  createVideo: vi.fn(), clearRetry: vi.fn(), retryVideo: vi.fn(), getProduction: vi.fn(),
  getReview: vi.fn(), getTimeline: vi.fn(), decideReview: vi.fn(), combineVideos: vi.fn(),
  saveChunkScript: vi.fn(), regenerateChunk: vi.fn(),
}));

const project = "fbb3da84-85dc-4993-af92-196ea57bcadf";
const attempt = "ca381a88-d9d0-4401-b64a-7fa4383f3834";
const chunk = (overrides: Partial<TimelineChunk> = {}): TimelineChunk => ({
  id: "5be4df37-903c-422a-a2fd-58a2b0327518", sequence: 3, duration_text: "9.00",
  start_text: "18.00", end_text: "27.00", url: "/api/clip", status: "ready", error: null,
  script: { characters: ["Ana"], scene_description: "A quiet hall", script: "Hola",
    opening_continuity: null, completed_action: null, starting_state: null,
    continuation_action: null, forbidden_repetition: null, ending_continuity: null,
    transition_to_next: null, story_mode: "dialogue", language: "Spanish" },
  ...overrides,
});

function view(item: TimelineChunk, last = false) {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  return render(<QueryClientProvider client={client}>
    <ChunkInspector chunk={item} count={7} projectId={project} attemptId={attempt} last={last} />
  </QueryClientProvider>);
}

it("saves an edited script before any generation is requested", async () => {
  vi.mocked(saveChunkScript).mockResolvedValue({} as never);
  view(chunk());
  fireEvent.click(screen.getByRole("button", { name: /Edit script/ }));
  fireEvent.change(screen.getByLabelText("Scene description"), { target: { value: "A rain-slick rooftop" } });
  fireEvent.click(screen.getByRole("button", { name: "Save script" }));
  await waitFor(() => expect(saveChunkScript).toHaveBeenCalled());
  const [, , , sent] = vi.mocked(saveChunkScript).mock.calls[0];
  expect(sent).toMatchObject({ scene_description: "A rain-slick rooftop", script: "Hola" });
  expect(regenerateChunk).not.toHaveBeenCalled();
});

it("warns about cost and the next-clip seam before regenerating", async () => {
  vi.mocked(regenerateChunk).mockResolvedValue({} as never);
  view(chunk());
  fireEvent.click(screen.getByRole("button", { name: /Regenerate clip/ }));
  expect(screen.getByText(/new paid video generation/)).toBeVisible();
  expect(screen.getByText(/cut into clip 4 may jump/)).toBeVisible();
  expect(screen.getByText(/must match 9.00s/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Regenerate" }));
  await waitFor(() => expect(regenerateChunk).toHaveBeenCalled());
  expect(vi.mocked(regenerateChunk).mock.calls[0].slice(0, 3)).toEqual([project, attempt, chunk().id]);
});

it("omits the seam warning for the final clip", () => {
  view(chunk({ sequence: 7 }), true);
  fireEvent.click(screen.getByRole("button", { name: /Regenerate clip/ }));
  expect(screen.queryByText(/may jump/)).toBeNull();
});

it("locks editing while a clip is regenerating and shows its failure", () => {
  view(chunk({ status: "generating", error: "The regenerated clip is 9.5s but the timeline expects 9s." }));
  expect(screen.getByText("Regenerating")).toBeVisible();
  expect(screen.getByRole("button", { name: /Edit script/ })).toBeDisabled();
  expect(screen.getByRole("button", { name: /Regenerate clip/ })).toBeDisabled();
  expect(screen.getByRole("alert")).toHaveTextContent("timeline expects 9s");
});

it("offers no regeneration for a clip with no recorded script", () => {
  view(chunk({ script: null }));
  expect(screen.queryByRole("button", { name: /Regenerate clip/ })).toBeNull();
  expect(screen.getByRole("link", { name: "Download this clip" })).toBeVisible();
});

it("applies a written edit to the clip under the playhead", async () => {
  const { ClipEditBar } = await import("@/features/production/components/ClipEditBar");
  vi.mocked(regenerateChunk).mockResolvedValue({} as never);
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  render(<QueryClientProvider client={client}>
    <ClipEditBar chunk={chunk()} projectId={project} attemptId={attempt} />
  </QueryClientProvider>);
  const apply = screen.getByRole("button", { name: /Apply/ });
  expect(apply).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Edit clip 3"), { target: { value: "make the lighting warmer" } });
  expect(apply).toBeEnabled();
  fireEvent.click(apply);
  await waitFor(() => expect(regenerateChunk).toHaveBeenCalled());
  const call = vi.mocked(regenerateChunk).mock.calls.at(-1)!;
  expect(call.slice(0, 3)).toEqual([project, attempt, chunk().id]);
  expect(call[5]).toBe("make the lighting warmer");
});

it("blocks editing while the clip is already being replaced", async () => {
  const { ClipEditBar } = await import("@/features/production/components/ClipEditBar");
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  render(<QueryClientProvider client={client}>
    <ClipEditBar chunk={chunk({ status: "generating" })} projectId={project} attemptId={attempt} />
  </QueryClientProvider>);
  expect(screen.getByLabelText("Edit clip 3")).toBeDisabled();
  expect(screen.getByRole("button", { name: /Apply/ })).toBeDisabled();
  expect(screen.getByText(/current version keeps playing/)).toBeVisible();
});
