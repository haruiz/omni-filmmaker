import { act, fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ProductionActions } from "@/features/production/components/ProductionActions";
import { createVideo } from "@/features/production/services/production";
vi.mock("@/features/production/services/production",()=>({createVideo:vi.fn(),clearRetry:vi.fn(),retryVideo:vi.fn(),getProduction:vi.fn(),getReview:vi.fn(),getTimeline:vi.fn(),decideReview:vi.fn()}));
it("disables repeated clicks while the start request awaits acknowledgment",async()=>{
  let finish!: (value: { status:"not_started";attempt_id:null })=>void;
  vi.mocked(createVideo).mockReturnValue(new Promise(resolve=>{finish=resolve;}));
  const client=new QueryClient();
  render(<QueryClientProvider client={client}><ProductionActions project="project" value={{status:"not_started",attempt_id:null}}/></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button",{name:"Create video"}));
  expect(await screen.findByRole("button",{name:"Requesting video…"})).toBeDisabled();
  fireEvent.click(screen.getByRole("button"));expect(createVideo).toHaveBeenCalledTimes(1);
  expect(vi.mocked(createVideo).mock.calls[0][1]).toMatch(/^[a-f0-9-]{36}$/);
  await act(async()=>finish({status:"not_started",attempt_id:null}));
});

it("requires acknowledgement before an unresolved retry",async()=>{
  const { retryVideo } = await import("@/features/production/services/production");
  const value = {
    attempt_id:"11111111-1111-4111-8111-111111111111",project_id:"22222222-2222-4222-8222-222222222222",
    status:"failed" as const,stage:"generating",version:2,
    created_at:"2026-09-09T00:00:00Z",updated_at:"2026-09-09T00:01:00Z",started_at:"2026-09-09T00:00:00Z",finished_at:"2026-09-09T00:01:00Z",
    completed_chunks:3,total_chunks:4,retry_allowed:false,outcome_unresolved:true,reconciliation_status:"pending" as const,fallbacks:[],
  };
  vi.mocked(retryVideo).mockResolvedValue({});
  render(<QueryClientProvider client={new QueryClient()}><ProductionActions project="project" value={value}/></QueryClientProvider>);
  expect(screen.getByRole("button",{name:"Retry creation"})).toBeDisabled();
  fireEvent.click(await screen.findByRole("button",{name:"Review retry options"}));
  expect(screen.getByRole("button",{name:"Start new attempt"})).toBeDisabled();
  expect(screen.getByText(/does not resume from the failed chunk/)).toBeVisible();
  fireEvent.click(screen.getByRole("button",{name:"Keep waiting"}));
  expect(retryVideo).not.toHaveBeenCalled();
  fireEvent.click(await screen.findByRole("button",{name:"Review retry options"}));
  fireEvent.click(screen.getByRole("checkbox",{name:/I accept possible duplicate/}));
  fireEvent.click(screen.getByRole("button",{name:"Start new attempt"}));
  await act(async()=>{});
  expect(retryVideo).toHaveBeenCalledWith("project",value.attempt_id,expect.any(String),true);
});
