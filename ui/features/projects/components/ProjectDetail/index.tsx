"use client";
import { useState, type ReactElement } from "react";
import NextLink from "next/link";
import { Alert, Box, Button, Chip, Paper, Stack, Typography } from "@mui/material";
import { useProject } from "../../queries/projects";
import type { MovieProject } from "../../models/project";
import { videoTypes } from "../../models/project";
import { ProductionPanel } from "@/features/production/components/ProductionPanel";
import { ReferencePreview } from "../ReferencePreview";
import { ProjectEditDialog } from "../ProjectEditDialog";

/** Present a saved draft with a persistent return action, story, and reference. */
export function ProjectDetail({ id, initial }: { id: string; initial?: MovieProject }): ReactElement {
  const query = useProject(id, initial);
  const project = query.data;
  const [editing,setEditing]=useState(false);
  return <Stack spacing={3}>
    <Box><Button component={NextLink} href="/projects" variant="outlined">← Back to projects</Button></Box>
    {query.error ? <Alert severity="error" action={<Button onClick={() => query.refetch()}>Retry</Button>}>{query.error.message}</Alert> : !project ? <Typography role="status">Loading project…</Typography> : <>
      <Box><Chip label="Draft movie project" size="small" color="primary" variant="outlined" sx={{ mb: 2 }} /><Typography variant="h4" component="h1" sx={{ overflowWrap: "anywhere" }}>{project.title}</Typography><Typography color="text.secondary" sx={{ mt: 1 }}>Review your story, movie settings, and visual direction.</Typography></Box>
      <Button variant="outlined" sx={{alignSelf:"start"}} onClick={()=>setEditing(true)}>Edit video inputs</Button>
      {editing&&<ProjectEditDialog project={project} onClose={()=>setEditing(false)}/>}
      <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", md: "minmax(0, 1.2fr) minmax(0, 1fr)" }, gap: 3, alignItems: "start" }}>
        <Stack spacing={3}>
          <Paper sx={{ p: 3 }}><Typography component="h2" variant="h6" sx={{ mb: 2 }}>Story brief</Typography><Typography sx={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{project.description}</Typography></Paper>
          <Paper sx={{ p: 3 }}><Typography component="h2" variant="h6" sx={{ mb: 2 }}>Movie settings</Typography><Box component="dl" sx={{ m: 0, display: "grid", gap: 2, "& dt": { color: "text.secondary", fontSize: 14 }, "& dd": { m: 0, overflowWrap: "anywhere" } }}>
            <Box><Typography component="dt">Duration</Typography><Typography component="dd">{project.duration_seconds} seconds</Typography></Box>
            <Box><Typography component="dt">Language</Typography><Typography component="dd">{project.language}</Typography></Box>
            <Box><Typography component="dt">Video type</Typography><Typography component="dd">{project.video_type}: {videoTypes[project.video_type]}</Typography></Box>
          </Box></Paper>
        </Stack>
        <Paper sx={{ p: 3, minWidth: 0 }}><Typography component="h2" variant="h6" sx={{ mb: 1 }}>Reference image</Typography><Typography color="text.secondary" variant="body2" sx={{ mb: 3 }}>The visual direction for your characters and environment.</Typography><Box sx={{ bgcolor: "background.default", borderRadius: 2, p: 1, textAlign: "center", "& img": { borderRadius: 1, display: "block", margin: "auto" } }}><ReferencePreview key={project.revision} path={`${project.reference_image.preview_path}?revision=${project.revision}`} /></Box><Typography variant="caption" color="text.secondary" sx={{ display: "block", mt: 2, overflowWrap: "anywhere" }}>{project.reference_image.filename}</Typography></Paper>
      </Box>
      <ProductionPanel key={project.revision} project={project.id} />
      <Paper component="details" sx={{ p: 3 }}><Box component="summary" sx={{ cursor: "pointer", fontWeight: 600 }}>Project storage</Box><Typography variant="body2" color="text.secondary" sx={{ mt: 2, overflowWrap: "anywhere" }}>Output folder: {project.output_uri}</Typography></Paper>
    </>}
  </Stack>;
}
