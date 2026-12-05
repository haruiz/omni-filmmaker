import { NextRequest } from "next/server";
import { csrfResponse } from "@/lib/auth/csrf";
export const runtime = "nodejs";
export async function GET(request: NextRequest) { return csrfResponse(request); }
