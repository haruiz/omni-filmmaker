"use client";
import { useState, type ReactNode } from "react";
import { QueryClientProvider } from "@tanstack/react-query";
import { SessionProvider } from "next-auth/react";
import { ThemeProvider, CssBaseline } from "@mui/material";
import { AppRouterCacheProvider } from "@mui/material-nextjs/v16-appRouter";
import { createQueryClient } from "@/lib/query/client";
import { theme } from "@/theme";
/** Own per-browser query/session providers and MUI's streaming style cache. */
export function AppProviders({ children }: { children: ReactNode }) {
  const [queryClient] = useState(createQueryClient);
  return <AppRouterCacheProvider><ThemeProvider theme={theme}><CssBaseline /><SessionProvider refetchOnWindowFocus refetchInterval={60}><QueryClientProvider client={queryClient}>{children}</QueryClientProvider></SessionProvider></ThemeProvider></AppRouterCacheProvider>;
}
