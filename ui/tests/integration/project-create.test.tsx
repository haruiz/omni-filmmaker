import { afterEach, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ProjectCreateForm } from "@/features/projects/components/ProjectCreateForm";
import { createProjectSchema } from "@/features/projects/forms/create-project/schema";

const { mutateAsync, replace } = vi.hoisted(() => ({ mutateAsync: vi.fn(), replace: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace, refresh: vi.fn() }) }));
vi.mock("@/features/projects/queries/projects", () => ({
  useGenerateDescription: () => ({ mutateAsync: vi.fn(), reset: vi.fn(), isPending: false }),
  useGenerateReference: () => ({ mutateAsync: vi.fn(), reset: vi.fn(), isPending: false }),
  useCreateProject: () => ({ mutateAsync, isPending: false, isError: false }),
}));
vi.mock("@/features/projects/services/projects", () => ({ imageDigest: vi.fn().mockResolvedValue("digest") }));
afterEach(() => { vi.unstubAllGlobals(); });

it("keeps edited fields through validation, image changes, rerenders, and a failed submission", async () => {
  const user = userEvent.setup();
  vi.stubGlobal("URL", class extends URL {
    static createObjectURL = vi.fn().mockReturnValue("blob:reference");
    static revokeObjectURL = vi.fn();
  });
  mutateAsync.mockRejectedValueOnce(new Error("Upload failed")).mockResolvedValueOnce({ id: "created" });
  const view = render(<ProjectCreateForm />);
  const title = screen.getByLabelText("Title");
  const description = screen.getByLabelText("Description");
  await user.type(title, "My movie");
  await user.type(description, "The first scene");
  await user.click(screen.getByRole("button", { name: "Create project" }));
  expect(await screen.findByText("Specify the video language.")).toBeVisible();
  expect(screen.getByLabelText("Duration in seconds")).toHaveFocus();
  expect(title).toHaveValue("My movie");
  expect(description).toHaveValue("The first scene");
  await user.type(description, " continues");
  await user.type(screen.getByLabelText("Duration in seconds"), "12.5");
  await user.type(screen.getByLabelText("Language"), "English");
  await user.selectOptions(screen.getByLabelText("Video type"), "mixed");
  const image = new File(["image"], "reference.png", { type: "image/png" });
  await user.upload(screen.getByLabelText("Reference image"), image);
  view.rerender(<ProjectCreateForm />);
  expect(description).toHaveValue("The first scene continues");
  await user.click(screen.getByRole("button", { name: "Create project" }));
  expect(await screen.findByText("Upload failed")).toBeVisible();
  expect(title).toHaveValue("My movie");
  expect(description).toHaveValue("The first scene continues");
  await user.click(screen.getByRole("button", { name: "Create project" }));
  await waitFor(() => expect(replace).toHaveBeenCalledWith("/projects/created"));
  expect(mutateAsync).toHaveBeenLastCalledWith([
    { title: "My movie", description: "The first scene continues", duration_seconds: "12.5", language: "English", video_type: "mixed" },
    image, expect.any(String), "digest", expect.any(Function),
  ]);
  expect(mutateAsync.mock.calls[0][0][2]).toBe(mutateAsync.mock.calls[1][0][2]);
});
it("preserves decimal duration and requires explicit video settings and image", () => {
  const value={title:"The Age of Empires",description:"A story",duration_seconds:"123.4567890123456789",language:"Spanish",video_type:"mixed",image:new File(["test"],"reference.png",{type:"image/png"})};
  expect(createProjectSchema.parse(value).duration_seconds).toBe(value.duration_seconds);
  for (const changes of [{duration_seconds:"0"},{duration_seconds:"NaN"},{language:""},{video_type:""},{image:undefined}]) expect(createProjectSchema.safeParse({...value,...changes}).success).toBe(false);
});


it("shows duration errors on blur and clears them while correcting without submitting", async () => {
  const user = userEvent.setup();
  render(<ProjectCreateForm />);
  const duration = screen.getByLabelText("Duration in seconds");
  await user.type(duration, "wwww");
  await user.tab();
  expect(await screen.findByText("Enter a finite positive duration.")).toBeVisible();
  expect(duration).toHaveAttribute("aria-invalid", "true");
  expect(mutateAsync).not.toHaveBeenCalled();
  await user.clear(duration);
  await user.type(duration, "12.5");
  await waitFor(() => expect(duration).toHaveAttribute("aria-invalid", "false"));
  expect(screen.queryByText("Enter a finite positive duration.")).not.toBeInTheDocument();
  expect(mutateAsync).not.toHaveBeenCalled();
});
