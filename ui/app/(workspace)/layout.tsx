import { getServerSession } from "next-auth";
import { redirect } from "next/navigation";
import { authOptions } from "@/lib/auth/options";
import { SessionBoundary } from "@/components/SessionBoundary";
import { WorkspaceShell } from "@/features/auth/components/WorkspaceShell";
export const dynamic = "force-dynamic";
export default async function WorkspaceLayout({ children }: { children: React.ReactNode }) {
  const session = await getServerSession(authOptions());
  if (!session?.user?.email) redirect("/login");
  return <SessionBoundary ownerId={session.user.id}><WorkspaceShell email={session.user.email}>{children}</WorkspaceShell></SessionBoundary>;
}
