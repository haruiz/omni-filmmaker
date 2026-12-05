import { beforeEach, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { useTimelinePlayback } from "@/features/production/hooks/useTimelinePlayback";
import { VideoPreview } from "@/features/production/components/VideoPreview";
const manifest = {attempt_id:"a",project_id:"p",duration_text:"2",movie_url:"/movie",chunks:[{id:"one",sequence:1,duration_text:"1",start_text:"0",end_text:"1",url:"/one",script:null,status:"ready" as const,error:null},{id:"two",sequence:2,duration_text:"1",start_text:"1",end_text:"2",url:"/two",script:null,status:"ready" as const,error:null}]};
function Fixture({ separate = false }: { separate?: boolean }) { const data = separate ? { ...manifest, movie_url: null } : manifest; const playback = useTimelinePlayback(data); return <><VideoPreview manifest={data} playback={playback}/><button onClick={() => playback.selectChunk(1)}>Second chunk</button><span data-testid="active">{playback.active}</span></>; }
beforeEach(() => { vi.spyOn(HTMLMediaElement.prototype,"load").mockImplementation(() => {}); vi.spyOn(HTMLMediaElement.prototype,"pause").mockImplementation(() => {}); vi.spyOn(HTMLMediaElement.prototype,"play").mockResolvedValue(); });
it("plays separate clips without requiring a combined movie", () => {
  render(<Fixture separate />);
  const video = screen.getByLabelText("Video preview");
  expect(video.getAttribute("src")).toBe("/one");
  expect(screen.getByRole("status")).toHaveTextContent("Clip 1 of 2");
  fireEvent.click(screen.getByRole("button", { name: "Second chunk" }));
  expect(video.getAttribute("src")).toBe("/two");
  fireEvent.click(screen.getByRole("button", { name: "Play all" }));
  expect(video.getAttribute("src")).toBe("/one");
});

it("plays every clip in order when no combined movie exists", async () => {
  render(<Fixture separate />);
  const video = screen.getByLabelText("Video preview") as HTMLVideoElement;
  fireEvent.click(screen.getByRole("button", { name: "Play all" }));
  expect(video.getAttribute("src")).toBe("/one");
  await act(async () => fireEvent.ended(video));
  expect(video.getAttribute("src")).toBe("/two");
  expect(screen.getByTestId("active")).toHaveTextContent("1");
  await act(async () => fireEvent.ended(video));
  expect(video.getAttribute("src")).toBe("/two");
  expect(video.pause).toHaveBeenCalled();
});

it("stops at the end of a single clip instead of advancing", async () => {
  render(<Fixture separate />);
  const video = screen.getByLabelText("Video preview") as HTMLVideoElement;
  fireEvent.click(screen.getByRole("button", { name: "Second chunk" }));
  expect(video.getAttribute("src")).toBe("/two");
  await act(async () => fireEvent.ended(video));
  expect(video.getAttribute("src")).toBe("/two");
});
it("replaces one player source and cleans up media on navigation", async () => {
  const view = render(<Fixture/>); const video = screen.getByLabelText("Video preview") as HTMLVideoElement;
  expect(video.getAttribute("src")).toBe("/movie");
  fireEvent.click(screen.getByRole("button",{name:"Second chunk"}));
  expect(video.getAttribute("src")).toBe("/two"); expect(document.querySelectorAll("video")).toHaveLength(1);
  await act(async () => fireEvent.loadedMetadata(video));
  expect(video.play).toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button",{name:"Play all"}));
  expect(video.getAttribute("src")).toBe("/movie");
  video.currentTime=1; fireEvent.timeUpdate(video); expect(screen.getByTestId("active")).toHaveTextContent("1");
  fireEvent.error(video); expect(screen.getByRole("button",{name:"Retry playback"})).toBeVisible();
  view.unmount(); expect(video.getAttribute("src")).toBeNull(); expect(video.pause).toHaveBeenCalled();
});

it("ignores obsolete media events, preserves final-frame selection, and retries playback without generation", async () => {
  render(<Fixture/>);const video=screen.getByLabelText("Video preview") as HTMLVideoElement;
  expect(video.controls).toBe(true);
  video.currentTime=0.999;fireEvent.timeUpdate(video);expect(screen.getByTestId("active")).toHaveTextContent("0");
  video.currentTime=1;fireEvent.timeUpdate(video);expect(screen.getByTestId("active")).toHaveTextContent("1");
  video.currentTime=2;fireEvent.timeUpdate(video);expect(screen.getByTestId("active")).toHaveTextContent("1");
  fireEvent.waiting(video);expect(screen.getByRole("status")).toHaveTextContent("Buffering");
  fireEvent.canPlay(video);expect(screen.getByRole("status")).toHaveTextContent("Clip 2 of 2");
  Object.defineProperty(video,"currentSrc",{configurable:true,value:new URL("/movie",document.baseURI).href});
  fireEvent.click(screen.getByRole("button",{name:"Second chunk"}));
  fireEvent.error(video);expect(screen.queryByRole("button",{name:"Retry playback"})).toBeNull();
  Object.defineProperty(video,"currentSrc",{configurable:true,value:new URL("/two",document.baseURI).href});
  fireEvent.error(video);fireEvent.click(screen.getByRole("button",{name:"Retry playback"}));
  expect(video.getAttribute("src")).toBe("/two");expect(screen.queryByRole("button",{name:"Retry playback"})).toBeNull();
  fireEvent.ended(video);expect(video.getAttribute("src")).toBe("/two");expect(video.pause).toHaveBeenCalled();
});
