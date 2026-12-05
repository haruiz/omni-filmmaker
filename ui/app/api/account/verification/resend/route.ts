import { NextRequest } from "next/server";
import { proxyJson } from "@/lib/http/server";
export const runtime = "nodejs";
export async function POST(request: NextRequest) { return proxyJson(request, "/v1/account/verification/resend", { anonymous: true }); }
