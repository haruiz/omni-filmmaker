import { afterEach, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SessionBoundary } from "@/components/SessionBoundary";

const { validate, router, client } = vi.hoisted(() => ({
  validate: vi.fn(),
  router: { replace: vi.fn(), refresh: vi.fn() },
  client: { clear: vi.fn() },
}));
vi.mock("next/navigation", () => ({ useRouter: () => router }));
vi.mock("next-auth/react", () => ({ useSession: () => ({ status: "authenticated" }) }));
vi.mock("@tanstack/react-query", () => ({ useQueryClient: () => client }));
vi.mock("@/lib/auth/browser-session", () => ({ validatedBrowserSession: validate }));
afterEach(() => { delete document.documentElement.dataset.privateHidden; });

it("preserves draft text and the selected file while revalidating the same owner on focus", async () => {
  const user = userEvent.setup();
  validate.mockResolvedValue({ user: { id: "owner" } });
  render(<SessionBoundary ownerId="owner"><input aria-label="Draft title" /><input aria-label="Reference" type="file" /></SessionBoundary>);
  const title = await screen.findByLabelText("Draft title");
  const reference = screen.getByLabelText("Reference") as HTMLInputElement;
  await user.type(title, "Unsaved movie");
  const image = new File(["image"], "reference.png", { type: "image/png" });
  await user.upload(reference, image);
  let finish!: (session: { user: { id: string } }) => void;
  validate.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  fireEvent.focus(window);
  expect(title).not.toBeVisible();
  expect(title).toBeInTheDocument();
  await act(async () => { finish({ user: { id: "owner" } }); });
  expect(screen.getByLabelText("Draft title")).toBe(title);
  expect(title).toBeVisible();
  expect(title).toHaveValue("Unsaved movie");
  expect(reference.files?.[0]).toBe(image);
});

it.each([null, { user: { id: "another-owner" } }])("discards private content when revalidation returns %j", async session => {
  validate.mockResolvedValueOnce({ user: { id: "owner" } });
  render(<SessionBoundary ownerId="owner"><input aria-label="Draft title" /></SessionBoundary>);
  await screen.findByLabelText("Draft title");
  validate.mockResolvedValueOnce(session);
  fireEvent.focus(window);
  await waitFor(() => expect(screen.queryByLabelText("Draft title")).not.toBeInTheDocument());
  expect(client.clear).toHaveBeenCalled();
  expect(router.replace).toHaveBeenCalledWith(session ? "/projects" : "/login");
});

it("keeps the draft concealed after a failed check and restores it after successful revalidation", async () => {
  validate.mockResolvedValueOnce({ user: { id: "owner" } });
  render(<SessionBoundary ownerId="owner"><input aria-label="Draft title" /></SessionBoundary>);
  const title = await screen.findByLabelText("Draft title");
  fireEvent.change(title, { target: { value: "Unsaved movie" } });
  validate.mockRejectedValueOnce(new Error("Offline"));
  await act(async () => { fireEvent.focus(window); });
  expect(title).not.toBeVisible();
  validate.mockResolvedValueOnce({ user: { id: "owner" } });
  await act(async () => { fireEvent.focus(window); });
  expect(title).toBeVisible();
  expect(title).toHaveValue("Unsaved movie");
});
