import { ProjectList } from "@/features/projects/components/ProjectList";
import { getInitialProjects } from "@/features/projects/services/server";
export default async function ProjectsPage() {return <ProjectList initial={await getInitialProjects()}/>;}
