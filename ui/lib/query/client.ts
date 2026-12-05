"use client";
import { QueryClient } from "@tanstack/react-query";
/** Construct a fresh cache per browser provider; never share server user data. */
export function createQueryClient() { return new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 0, refetchOnWindowFocus: true } } }); }
