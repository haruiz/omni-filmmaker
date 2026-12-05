import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { DescriptionGenerator } from "@/features/projects/components/DescriptionGenerator";
import { generateDescription } from "@/features/projects/services/projects";

vi.mock("@/features/projects/services/projects",()=>({generateDescription:vi.fn()}));

it("requires explicit acceptance and keeps draft generation separate from form submission",async()=>{
  vi.mocked(generateDescription).mockResolvedValue("A robot discovers a hidden garden.");
  const select=vi.fn(),submit=vi.fn(event=>event.preventDefault());
  render(<QueryClientProvider client={new QueryClient()}><form onSubmit={submit}><DescriptionGenerator onSelect={select}/></form></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button",{name:"Generate description"}));
  expect(await screen.findByText("Describe your movie idea.")).toBeVisible();
  expect(generateDescription).not.toHaveBeenCalled();
  fireEvent.change(screen.getByLabelText("Movie idea"),{target:{value:"robot garden"}});
  fireEvent.click(screen.getByRole("button",{name:"Generate description"}));
  expect(await screen.findByLabelText("Generated description preview")).toHaveValue("A robot discovers a hidden garden.");
  expect(select).not.toHaveBeenCalled();
  expect(submit).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button",{name:"Use this description"}));
  expect(select).toHaveBeenCalledWith("A robot discovers a hidden garden.");
});

it("shows errors without accepting or retrying a failed draft",async()=>{
  vi.mocked(generateDescription).mockRejectedValue(new Error("Quota exhausted"));
  const select=vi.fn();
  render(<QueryClientProvider client={new QueryClient()}><DescriptionGenerator onSelect={select}/></QueryClientProvider>);
  fireEvent.change(screen.getByLabelText("Movie idea"),{target:{value:"robot garden"}});
  fireEvent.click(screen.getByRole("button",{name:"Generate description"}));
  expect(await screen.findByText("Quota exhausted")).toBeVisible();
  expect(generateDescription).toHaveBeenCalledTimes(1);
  expect(select).not.toHaveBeenCalled();
});
