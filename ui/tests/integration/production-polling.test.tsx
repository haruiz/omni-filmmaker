import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useProduction } from "@/features/production/queries/production";
import { getProduction } from "@/features/production/services/production";
import { attemptSchema } from "@/features/production/models/production";
import { ProductionStatus } from "@/features/production/components/ProductionStatus";
vi.mock("@/features/production/services/production", () => ({ getProduction: vi.fn(), getReview: vi.fn(), getTimeline: vi.fn(), createVideo: vi.fn(), retryVideo: vi.fn(), decideReview: vi.fn() }));
const id="00000000-0000-4000-8000-000000000001";
const pending=attemptSchema.parse({attempt_id:id,project_id:id,status:"failed",stage:null,version:1,created_at:"2026-09-09T00:00:00Z",updated_at:"2026-09-09T00:01:00Z",started_at:null,finished_at:"2026-09-09T00:01:00Z",completed_chunks:0,total_chunks:null,retry_allowed:false,outcome_unresolved:true,reconciliation_status:"pending"});
function Fixture(){const query=useProduction(id);return <button onClick={()=>query.refetch()}>Refresh {query.data?.status === "failed" && query.data.retry_allowed ? "resolved" : "pending"}</button>;}
afterEach(()=>vi.useRealTimers());
it("polls failed pending every two seconds, stops when resolved, and retains manual refresh",async()=>{
  vi.useFakeTimers();vi.mocked(getProduction).mockResolvedValue(pending);
  const client=new QueryClient({defaultOptions:{queries:{retry:false}}});client.setQueryData(["production",id],pending);
  const view=render(<QueryClientProvider client={client}><Fixture/></QueryClientProvider>);
  await act(()=>vi.advanceTimersByTimeAsync(10));const initial=vi.mocked(getProduction).mock.calls.length;
  await act(()=>vi.advanceTimersByTimeAsync(2000));expect(vi.mocked(getProduction).mock.calls.length).toBe(initial+1);
  vi.mocked(getProduction).mockResolvedValue({...pending,version:2,outcome_unresolved:false,retry_allowed:true,reconciliation_status:"resolved"});
  await act(()=>vi.advanceTimersByTimeAsync(2000));expect(screen.getByRole("button")).toHaveTextContent("resolved");
  const resolved=vi.mocked(getProduction).mock.calls.length;
  await act(()=>vi.advanceTimersByTimeAsync(6000));expect(vi.mocked(getProduction).mock.calls.length).toBe(resolved);
  fireEvent.click(screen.getByRole("button"));await act(()=>vi.advanceTimersByTimeAsync(10));expect(vi.mocked(getProduction).mock.calls.length).toBe(resolved+1);
  view.unmount();client.clear();
});
it("marks pending status stale after six seconds since successful confirmation",async()=>{
  vi.useFakeTimers();vi.setSystemTime(20000);
  render(<ProductionStatus value={pending} confirmedAt={20000}/>);
  expect(screen.queryByRole("alert")).toBeNull();
  await act(()=>vi.advanceTimersByTimeAsync(6000));expect(screen.getByRole("alert")).toHaveTextContent("Status may be stale");
});

vi.mock("@/features/projects/services/projects", () => ({ getProjects: vi.fn(), getProject: vi.fn(), createProject: vi.fn() }));
it("keeps list polling for pending failures and other active projects, including after remount", async () => {
  const { useProjects } = await import("@/features/projects/queries/projects");
  const { getProjects } = await import("@/features/projects/services/projects");
  const resolved = {...pending, version:2, outcome_unresolved:false, retry_allowed:true, reconciliation_status:"resolved" as const};
  const active = {...pending, attempt_id:"00000000-0000-4000-8000-000000000002", status:"processing" as const, finished_at:null, outcome_unresolved:false, reconciliation_status:"none" as const};
  const makePage = (values: typeof pending[]) => ({items:values.map((production,index)=>({id:String(index), production})),next_cursor:null}) as Awaited<ReturnType<typeof getProjects>>;
  vi.useFakeTimers();
  vi.mocked(getProjects).mockResolvedValue(makePage([pending,active]));
  const client=new QueryClient({defaultOptions:{queries:{retry:false}}});
  function ListFixture(){useProjects();return null;}
  const mount=()=>render(<QueryClientProvider client={client}><ListFixture/></QueryClientProvider>);
  let view=mount(); await act(()=>vi.advanceTimersByTimeAsync(10));
  const initial=vi.mocked(getProjects).mock.calls.length;
  await act(()=>vi.advanceTimersByTimeAsync(2000));expect(vi.mocked(getProjects).mock.calls.length).toBe(initial+1);
  view.unmount();view=mount();await act(()=>vi.advanceTimersByTimeAsync(10));
  vi.mocked(getProjects).mockResolvedValue(makePage([resolved,active]));
  await act(()=>vi.advanceTimersByTimeAsync(2000));const stillActive=vi.mocked(getProjects).mock.calls.length;
  await act(()=>vi.advanceTimersByTimeAsync(2000));expect(vi.mocked(getProjects).mock.calls.length).toBe(stillActive+1);
  vi.mocked(getProjects).mockResolvedValue(makePage([resolved]));
  await act(()=>vi.advanceTimersByTimeAsync(2000));const stopped=vi.mocked(getProjects).mock.calls.length;
  await act(()=>vi.advanceTimersByTimeAsync(6000));expect(vi.mocked(getProjects).mock.calls.length).toBe(stopped);
  view.unmount();client.clear();
});
