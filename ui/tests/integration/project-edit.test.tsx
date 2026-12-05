import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ProjectEditDialog } from "@/features/projects/components/ProjectEditDialog";
import { editProject, generateReference, generateDescription } from "@/features/projects/services/projects";
import type { MovieProject } from "@/features/projects/models/project";

vi.mock("@/features/projects/services/projects",()=>({editProject:vi.fn(),generateReference:vi.fn(),generateDescription:vi.fn(),getProject:vi.fn()}));
afterEach(()=>vi.unstubAllGlobals());

const project:MovieProject={id:"11111111-1111-4111-8111-111111111111",revision:"revision",title:"A garden",description:"Old story",duration_seconds:"9",language:"English",video_type:"narrative",status:"draft",output_uri:"gs://fixture/project/",created_at:"2026-09-09T00:00:00Z",reference_image:{id:"image",filename:"old.png",content_type:"image/png",size_bytes:100,preview_path:"/api/projects/project/reference"},production:{status:"not_started",attempt_id:null}};

it("requires explicit selection of a generated preview and saves edited inputs with that file",async()=>{
  vi.stubGlobal("URL",class extends URL{static createObjectURL=vi.fn().mockReturnValue("blob:generated");static revokeObjectURL=vi.fn();});
  const image=new File(["image"],"generated.png",{type:"image/png"});
  vi.mocked(generateReference).mockResolvedValue(image);
  vi.mocked(editProject).mockResolvedValue({...project,revision:"next",description:"New story",duration_seconds:"12.5"});
  const done=vi.fn(),client=new QueryClient({defaultOptions:{queries:{retry:false}}});
  render(<QueryClientProvider client={client}><ProjectEditDialog project={project} onClose={done}/></QueryClientProvider>);
  fireEvent.change(screen.getByLabelText("Description"),{target:{value:"New story"}});
  fireEvent.change(screen.getByLabelText("Duration in seconds"),{target:{value:"12.5"}});
  fireEvent.change(screen.getByLabelText("Image generation prompt"),{target:{value:"A moonlit garden"}});
  fireEvent.click(screen.getByRole("button",{name:"Generate image"}));
  expect(await screen.findByRole("img",{name:"Generated reference preview"})).toBeVisible();
  expect(editProject).not.toHaveBeenCalled();
  expect(screen.getByRole("img",{name:"Current reference"})).toBeVisible();
  fireEvent.click(screen.getByRole("button",{name:"Use this image"}));
  expect(await screen.findByRole("img",{name:"Replacement reference"})).toBeVisible();
  fireEvent.click(screen.getByRole("button",{name:"Save changes"}));
  await waitFor(()=>expect(done).toHaveBeenCalled());
  expect(editProject).toHaveBeenCalledWith(project.id,"revision","New story","12.5","English","narrative",image);
  expect(client.getQueryData(["production",project.id])).toEqual({status:"not_started",attempt_id:null});
});

it("keeps edits and the current image when saving fails",async()=>{
  vi.mocked(editProject).mockRejectedValue(new Error("Recovery is still running."));
  const client=new QueryClient(),done=vi.fn();
  render(<QueryClientProvider client={client}><ProjectEditDialog project={project} onClose={done}/></QueryClientProvider>);
  fireEvent.change(screen.getByLabelText("Description"),{target:{value:"Keep these edits"}});
  fireEvent.click(screen.getByRole("button",{name:"Save changes"}));
  expect(await screen.findByText("Recovery is still running.")).toBeVisible();
  expect(screen.getByLabelText("Description")).toHaveValue("Keep these edits");
  expect(done).not.toHaveBeenCalled();
  expect(editProject).toHaveBeenLastCalledWith(project.id,"revision","Keep these edits","9","English","narrative",undefined);
});

it("fills the editable description only after accepting a Flash draft",async()=>{
  vi.mocked(generateDescription).mockResolvedValue("A robot discovers a garden.");
  render(<QueryClientProvider client={new QueryClient()}><ProjectEditDialog project={project} onClose={vi.fn()}/></QueryClientProvider>);
  fireEvent.change(screen.getByLabelText("Movie idea"),{target:{value:"robot garden"}});
  fireEvent.click(screen.getByRole("button",{name:"Generate description"}));
  expect(await screen.findByLabelText("Generated description preview")).toHaveValue("A robot discovers a garden.");
  expect(screen.getByLabelText("Description")).toHaveValue("Old story");
  expect(editProject).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button",{name:"Use this description"}));
  expect(screen.getByLabelText("Description")).toHaveValue("A robot discovers a garden.");
  fireEvent.change(screen.getByLabelText("Description"),{target:{value:"My revised robot story"}});
  expect(screen.getByLabelText("Description")).toHaveValue("My revised robot story");
  expect(editProject).not.toHaveBeenCalled();
});

it("saves an edited language and video type", async () => {
  vi.mocked(editProject).mockResolvedValue({...project, revision: "next", language: "Spanish", video_type: "dialogue"});
  const client = new QueryClient();
  render(<QueryClientProvider client={client}><ProjectEditDialog project={project} onClose={vi.fn()}/></QueryClientProvider>);
  fireEvent.change(screen.getByLabelText("Language"), {target: {value: "Spanish"}});
  fireEvent.change(screen.getByLabelText("Video type"), {target: {value: "dialogue"}});
  fireEvent.click(screen.getByRole("button", {name: "Save changes"}));
  await waitFor(() => expect(editProject).toHaveBeenCalled());
  expect(editProject).toHaveBeenLastCalledWith(project.id, "revision", "Old story", "9", "Spanish", "dialogue", undefined);
});

it("rejects an empty language before saving", async () => {
  const client = new QueryClient();
  render(<QueryClientProvider client={client}><ProjectEditDialog project={project} onClose={vi.fn()}/></QueryClientProvider>);
  fireEvent.change(screen.getByLabelText("Language"), {target: {value: "   "}});
  fireEvent.click(screen.getByRole("button", {name: "Save changes"}));
  expect(await screen.findByText("Specify the video language.")).toBeVisible();
  expect(editProject).not.toHaveBeenCalled();
});
