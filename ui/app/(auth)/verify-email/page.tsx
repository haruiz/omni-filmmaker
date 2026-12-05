import { VerifyEmailForm } from "@/features/auth/components/VerifyEmailForm";
import { Stack } from "@mui/material";
import { ResendVerificationForm } from "@/features/auth/components/ResendVerificationForm";
import type { Metadata } from "next";
export const metadata: Metadata = { referrer: "no-referrer" };
export default async function Page({ searchParams }: PageProps<"/verify-email">) {
  const query = await searchParams;
  return <Stack spacing={4}><VerifyEmailForm token={typeof query.token === "string" ? query.token : ""} /><ResendVerificationForm /></Stack>;
}
