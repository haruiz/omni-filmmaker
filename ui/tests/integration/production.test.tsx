import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { needsPolling, attemptSchema } from "@/features/production/models/production";
import { reviewFormSchema } from "@/features/production/forms/screenplay-review/schema";
import { ProductionFallbackNotice } from "@/features/production/components/ProductionFallbackNotice";
import { ChunkTimeline } from "@/features/production/components/ChunkTimeline";

const id = "00000000-0000-4000-8000-000000000001";
const failed = { attempt_id:id,project_id:id,status:"failed",stage:null,version:1,created_at:"2026-09-09T00:00:00Z",updated_at:"2026-09-09T00:01:00Z",started_at:null,finished_at:"2026-09-09T00:01:00Z",completed_chunks:0,total_chunks:null,retry_allowed:false,outcome_unresolved:true,reconciliation_status:"pending" };
describe("production contracts", () => {
  it("continues polling failed unresolved attempts and stops when resolved", () => {
    expect(needsPolling(attemptSchema.parse(failed))).toBe(true);
    expect(needsPolling(attemptSchema.parse({...failed,outcome_unresolved:false,reconciliation_status:"resolved",retry_allowed:true}))).toBe(false);
    expect(attemptSchema.safeParse({...failed,finished_at:null}).success).toBe(false);
  });
  it("validates revision notes with Zod and strips whitespace", () => {
    expect(reviewFormSchema.safeParse({decision:"revise",feedback:"   "}).success).toBe(false);
    expect(reviewFormSchema.safeParse({decision:"revise",feedback:"x".repeat(2001)}).success).toBe(false);
    expect(reviewFormSchema.parse({decision:"revise",feedback:"  Shorter opening  "})).toEqual({decision:"revise",feedback:"Shorter opening"});
    expect(reviewFormSchema.safeParse({decision:"approve",feedback:"hidden revisions"}).success).toBe(false);
  });
  it("renders persisted fallback attribution safely after remount", () => {
    const notice = {id,chunk_id:id,chunk_sequence:2,original_generation_path:"extension",fallback_generation_path:"reference_to_video",reason:"<script>reason</script>"};
    const first = render(<ProductionFallbackNotice notice={notice}/>);
    expect(screen.getByRole("alert")).toHaveTextContent("Chunk 2 used reference to video instead of extension");
    expect(document.querySelector("script")).toBeNull(); first.unmount();
    render(<ProductionFallbackNotice notice={JSON.parse(JSON.stringify(notice))}/>);
    expect(screen.getByRole("alert")).toHaveTextContent(notice.reason);
  });
  it("offers explicit chunk selection with accessible pressed state", () => {
    const select = vi.fn();
    render(<ChunkTimeline manifest={{attempt_id:id,project_id:id,duration_text:"2",movie_url:"/movie",chunks:[{id,sequence:1,duration_text:"2",start_text:"0",end_text:"2",url:"/chunk",script:null,status:"ready" as const,error:null}]}} active={0} select={select} playhead={0}/>);
    const button = screen.getByRole("button",{name:/Clip 1/});
    expect(button).toHaveAttribute("aria-pressed","true"); fireEvent.click(button); expect(select).toHaveBeenCalledWith(0);
  });
});
