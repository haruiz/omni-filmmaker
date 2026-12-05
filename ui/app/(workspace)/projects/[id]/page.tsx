import { ProjectDetail } from "@/features/projects/components/ProjectDetail";
import { getInitialProject } from "@/features/projects/services/server";
export default async function Page({params}:PageProps<"/projects/[id]">) {const {id}=await params;return <ProjectDetail id={id} initial={await getInitialProject(id)}/>;}
