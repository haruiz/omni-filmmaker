import { LoginForm } from "@/features/auth/components/LoginForm";
export default async function Page({ searchParams }: PageProps<"/login">) {
  const query=await searchParams;
  return <LoginForm providerError={typeof query.error==="string" ? query.error : undefined} />;
}
