"use client";
import type { ReactElement } from "react";
import NextLink from "next/link";
import { Alert, Box, Button, Link, Paper, Skeleton, Stack, Typography } from "@mui/material";
import type { ProjectPage } from "../../models/project";
import { ProductionStatus } from "@/features/production/components/ProductionStatus";
import { ProductionActions } from "@/features/production/components/ProductionActions";
import { useProjects } from "../../queries/projects";

/** Render the project library with explicit actions and recoverable query states. */
export function ProjectList({ initial }: { initial?: ProjectPage }): ReactElement {
  const query = useProjects(initial);
  return <Stack spacing={3}>
    <Stack direction={{ xs: "column", sm: "row" }} spacing={2} sx={{ justifyContent: "space-between", alignItems: { sm: "center" } }}>
      <Box><Typography component="h1" variant="h4">Your movie projects</Typography><Typography color="text.secondary" sx={{ mt: 1 }}>Keep your stories, settings, and reference images in one place.</Typography></Box>
      <Button component={NextLink} href="/projects/new" variant="contained" sx={{ flexShrink: 0 }}>Create a project</Button>
    </Stack>
    {query.isPending && <Box role="status" aria-label="Loading projects"><Skeleton height={170} variant="rounded" /><Typography sx={{ mt: 2 }}>Loading projects…</Typography></Box>}
    {query.error && <Alert severity="error" action={<Button onClick={() => query.refetch()}>Retry</Button>}>{query.error.message}</Alert>}
    {query.data?.pages[0].items.length === 0 && <Paper sx={{ p: { xs: 3, md: 7 }, textAlign: "center" }}><Typography variant="h6">Your next story starts here</Typography><Typography color="text.secondary" sx={{ mt: 1, mb: 3 }}>No movie projects yet. Start with your story and reference image.</Typography><Button component={NextLink} href="/projects/new" variant="contained">Create your first project</Button></Paper>}
    <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", md: "repeat(2, minmax(0, 1fr))" }, gap: 3 }}>
      {query.data?.pages.flatMap(page => page.items).map(project => <Paper component="article" key={project.id} sx={{ p: 3, display: "flex", flexDirection: "column", gap: 2, minWidth: 0 }}>
        <Stack direction="row" sx={{ alignItems: "center", justifyContent: "space-between" }}><Typography variant="overline" color="text.secondary">Movie project</Typography><ProductionStatus value={project.production} confirmedAt={query.dataUpdatedAt}/></Stack>
        <Link component={NextLink} href={`/projects/${project.id}`} variant="h6" underline="hover" color="text.primary" sx={{ overflowWrap: "anywhere" }}>{project.title}</Link>
        <Typography color="text.secondary" sx={{ display: "-webkit-box", WebkitLineClamp: 3, WebkitBoxOrient: "vertical", overflow: "hidden", overflowWrap: "anywhere" }}>{project.description}</Typography>
        <Typography variant="body2" color="text.secondary" sx={{ overflowWrap: "anywhere" }}>{project.duration_seconds} seconds · {project.language} · {project.video_type}</Typography>
        <ProductionActions project={project.id} value={project.production} />
        <Box sx={{ mt: "auto", pt: 2, borderTop: 1, borderColor: "divider" }}><Button component={NextLink} href={`/projects/${project.id}`} variant="outlined" aria-label={`View details for ${project.title}`}>View details <Box component="span" aria-hidden="true" sx={{ ml: 2 }}>→</Box></Button></Box>
      </Paper>)}
    </Box>
    <Button onClick={() => query.refetch()} disabled={query.isFetching}>Refresh projects</Button>
    {query.hasNextPage && <Button onClick={() => query.fetchNextPage()} disabled={query.isFetchingNextPage}>{query.isFetchingNextPage ? "Loading more…" : "Load more projects"}</Button>}
  </Stack>;
}
