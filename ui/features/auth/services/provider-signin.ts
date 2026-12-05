"use client";
import { signIn } from "next-auth/react";
/** Delegate provider redirect and CSRF to NextAuth, with a fixed safe return destination. */
export async function providerSignIn(provider: "google" | "github") { await signIn(provider,{callbackUrl:"/projects"}); }
