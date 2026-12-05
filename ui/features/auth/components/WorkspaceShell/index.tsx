"use client";

import type { ReactElement, ReactNode } from "react";
import NextLink from "next/link";
import { usePathname } from "next/navigation";
import { AppBar, Box, Breadcrumbs, Button, Container, Link, Stack, Toolbar, Typography } from "@mui/material";
import { SignOutButton } from "../SignOutButton";

/** Provide persistent workspace navigation and location context around private pages. */
export function WorkspaceShell({ children, email }: { children: ReactNode; email: string }): ReactElement {
  const pathname = usePathname();
  const isList = pathname === "/projects";
  const isNew = pathname === "/projects/new";
  return <>
    <Link href="#main-content" className="skip-link">Skip to content</Link>
    <AppBar position="static" color="inherit" elevation={0} sx={{ borderBottom: 1, borderColor: "divider" }}>
      <Container maxWidth="lg">
        <Toolbar disableGutters sx={{ gap: 2, py: 2, flexWrap: "wrap" }}>
          <Box sx={{ flexGrow: 1 }}>
            <Link component={NextLink} href="/projects" color="text.primary" underline="none" sx={{ fontSize: 20, fontWeight: 750, letterSpacing: "-.6px" }}>Omni Filmmaker</Link>
            <Typography variant="caption" sx={{ display: "block" }} color="text.secondary">Your private movie workspace</Typography>
          </Box>
          <Typography variant="body2" color="text.secondary" sx={{ maxWidth: 240, overflowWrap: "anywhere", display: { xs: "none", sm: "block" } }}>{email}</Typography>
          <SignOutButton />
        </Toolbar>
        <Stack component="nav" aria-label="Workspace" direction="row" spacing={1} sx={{ pb: 2 }}>
          <Button component={NextLink} href="/projects" variant={isList || !isNew ? "contained" : "text"} aria-current={isList ? "page" : undefined}>All projects</Button>
          <Button component={NextLink} href="/projects/new" variant={isNew ? "contained" : "text"} aria-current={isNew ? "page" : undefined}>New project</Button>
        </Stack>
      </Container>
    </AppBar>
    <Container component="main" id="main-content" tabIndex={-1} maxWidth="lg" sx={{ py: { xs: 3, md: 5 } }}>
      <Breadcrumbs aria-label="Breadcrumb" sx={{ mb: 3 }}>
        {isList ? <Typography variant="body2" color="text.secondary">Workspace</Typography> : <Link component={NextLink} href="/projects" variant="body2">Projects</Link>}
        <Typography variant="body2" color="text.primary" aria-current="page">{isList ? "All projects" : isNew ? "New project" : pathname.endsWith("/timeline") ? "Video timeline" : "Project details"}</Typography>
      </Breadcrumbs>
      {children}
    </Container>
  </>;
}
