import type { ReactElement } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { render as renderView, screen, within } from "@testing-library/react";
import { WorkspaceShell } from "@/features/auth/components/WorkspaceShell";
import { ProjectList } from "@/features/projects/components/ProjectList";
import { ProjectDetail } from "@/features/projects/components/ProjectDetail";
import type { MovieProject } from "@/features/projects/models/project";

function render(view: ReactElement) { const client = new QueryClient({ defaultOptions: { queries: { enabled: false } } }); return renderView(<QueryClientProvider client={client}>{view}</QueryClientProvider>); }

const state = vi.hoisted(() => ({ pathname: "/projects", error: false }));
vi.mock("next/navigation", () => ({ usePathname: () => state.pathname }));
vi.mock("@/features/auth/queries/logout", () => ({ useLogout: () => ({ mutate: vi.fn(), isPending: false }) }));
vi.mock("@/features/projects/queries/projects", () => ({
  useProjects: (initial: unknown) => ({ data: { pages: [initial] } }),
  useProject: (_id: string, initial: unknown) => ({ data: initial, error: state.error ? new Error("Project unavailable") : null }),
}));
const project: MovieProject = {
  id: "movie-1", revision: "revision-1", title: "A new horizon", description: "A journey across the mountains.",
  duration_seconds: "12.5", language: "English", video_type: "mixed", status: "draft",
  output_uri: "gs://test/movie-1", created_at: "2026-09-09T00:00:00Z",
  reference_image: { id: "image-1", filename: "mountains.png", content_type: "image/png", size_bytes: 100, preview_path: "/api/projects/movie-1/reference" },
};

it("makes the project library and creation page reachable from project details", () => {
  state.pathname = "/projects/movie-1";
  render(<WorkspaceShell email="viewer@example.com"><ProjectDetail id={project.id} initial={project}/></WorkspaceShell>);
  const navigation = within(screen.getByRole("navigation", { name: "Workspace" }));
  expect(navigation.getByRole("link", { name: "All projects" })).toHaveAttribute("href", "/projects");
  expect(navigation.getByRole("link", { name: "New project" })).toHaveAttribute("href", "/projects/new");
  expect(screen.getByRole("link", { name: /Back to projects/ })).toHaveAttribute("href", "/projects");
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(project.title);
});

it("exposes an explicit details action for each listed project", () => {
  render(<ProjectList initial={{ items: [project], next_cursor: null }}/>);
  expect(screen.getByRole("link", { name: `View details for ${project.title}` })).toHaveAttribute("href", `/projects/${project.id}`);
});

it("keeps a return route available when project loading fails", () => {
  state.error = true;
  render(<ProjectDetail id="missing"/>);
  expect(screen.getByRole("alert")).toHaveTextContent("Project unavailable");
  expect(screen.getByRole("link", { name: /Back to projects/ })).toHaveAttribute("href", "/projects");
  state.error = false;
});
