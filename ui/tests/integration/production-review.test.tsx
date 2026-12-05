import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ScreenplayReviewForm } from "@/features/production/components/ScreenplayReviewForm";
import { decideReview } from "@/features/production/services/production";
vi.mock("@/features/production/services/production",()=>({createVideo:vi.fn(),clearRetry:vi.fn(),retryVideo:vi.fn(),getProduction:vi.fn(),getReview:vi.fn(),getTimeline:vi.fn(),decideReview:vi.fn()}));
it("requires valid trimmed revision notes and sends the displayed version only after correction",async()=>{
  vi.mocked(decideReview).mockResolvedValue({accepted:true});
  const client=new QueryClient(), done=vi.fn();
  render(<QueryClientProvider client={client}><ScreenplayReviewForm project="project" review={{id:"review",attempt_id:"attempt",version:3,screenplay:"A story",decision:"pending"}} onComplete={done}/></QueryClientProvider>);
  fireEvent.click(screen.getByLabelText("Request changes"));
  fireEvent.click(screen.getByRole("button",{name:"Request revision"}));
  expect(await screen.findByText("Describe the changes you want.")).toBeVisible();expect(decideReview).not.toHaveBeenCalled();
  fireEvent.change(screen.getByLabelText("Revision notes"),{target:{value:"  A shorter opening  "}});
  fireEvent.click(screen.getByRole("button",{name:"Request revision"}));
  await waitFor(()=>expect(done).toHaveBeenCalled());
  expect(vi.mocked(decideReview).mock.calls[0].slice(0,5)).toEqual(["project","attempt","review",3,{decision:"revise",feedback:"A shorter opening"}]);
});
