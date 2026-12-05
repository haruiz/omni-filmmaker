import { ForgotPasswordForm } from "@/features/auth/components/ForgotPasswordForm";
import type { Metadata } from "next";
export const metadata:Metadata={referrer:"no-referrer"};
export default function Page() { return <ForgotPasswordForm/>; }
