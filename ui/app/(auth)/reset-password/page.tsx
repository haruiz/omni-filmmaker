import { ResetPasswordForm } from "@/features/auth/components/ResetPasswordForm";
import type { Metadata } from "next";
export const metadata:Metadata={referrer:"no-referrer"};
export default async function Page({searchParams}:PageProps<"/reset-password">) { const query=await searchParams; return <ResetPasswordForm token={typeof query.token==="string" ? query.token : ""}/>; }
