"use client";
import { getSession } from "next-auth/react";
/** Revalidate through NextAuth's backend-validated public projection. */
export async function validatedBrowserSession() {return getSession();}
