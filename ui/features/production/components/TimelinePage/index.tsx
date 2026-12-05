"use client";
import NextLink from "next/link";
import { Alert, Box, Button, Chip, CircularProgress, Divider, Paper, Stack, Typography } from "@mui/material";
import { useCombineVideos, useProduction, useTimeline } from "../../queries/production";
import { useTimelinePlayback } from "../../hooks/useTimelinePlayback";
import { VideoPreview, timecode } from "../VideoPreview";
import { ChunkTimeline } from "../ChunkTimeline";
import { ChunkInspector } from "../ChunkInspector";
import { ClipEditBar } from "../ClipEditBar";
import type { Production } from "../../models/production";
import type { Timeline } from "../../models/timeline";
import { editorSurface } from "@/theme";
import { ApiError } from "@/lib/http/client";

/** Compose the editor: program monitor, sequence track, and clip inspector. */
function Editor({ manifest }: { manifest: Timeline }) {
  const playback = useTimelinePlayback(manifest);
  const combine = useCombineVideos(manifest.project_id, manifest.attempt_id);
  const chunk = manifest.chunks[playback.active] ?? manifest.chunks[0];
  const scale = playback.mode === "all" ? playback.total : playback.duration;
  const head = playback.mode === "all" ? playback.globalPosition : playback.position;

  /** Transport shortcuts, ignored while a control or the player has focus. */
  const onKeyDown = (event: React.KeyboardEvent) => {
    const tag = (event.target as HTMLElement).tagName;
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "VIDEO") return;
    const jump = event.shiftKey ? 5 : 1;
    const actions: Record<string, () => void> = {
      " ": playback.toggle,
      ArrowLeft: () => playback.seek(head - jump),
      ArrowRight: () => playback.seek(head + jump),
      Home: () => playback.seek(0),
      End: () => playback.seek(scale),
    };
    const action = actions[event.key];
    if (!action) return;
    event.preventDefault();
    action();
  };

  return <Stack spacing={2} sx={{ minWidth: 0 }} onKeyDown={onKeyDown} tabIndex={-1}
    aria-keyshortcuts="Space ArrowLeft ArrowRight Home End">
    <Stack direction={{ xs: "column", lg: "row" }} spacing={2} sx={{ alignItems: "stretch", minWidth: 0 }}>
      <Paper variant="outlined" sx={{ p: { xs: 1.5, md: 2 }, flex: 3, minWidth: 0, bgcolor: editorSurface.panel }}>
        <Stack spacing={1.5}>
          <VideoPreview manifest={manifest} playback={playback} />
          <Divider />
          <ClipEditBar chunk={chunk} projectId={manifest.project_id} attemptId={manifest.attempt_id} />
        </Stack>
      </Paper>
      <Box sx={{ flex: 2, minWidth: 0 }}><ChunkInspector chunk={chunk} count={manifest.chunks.length} projectId={manifest.project_id}
        attemptId={manifest.attempt_id} last={playback.active === manifest.chunks.length - 1} /></Box>
    </Stack>

    <Paper variant="outlined" sx={{ p: { xs: 1.5, md: 2 }, minWidth: 0, bgcolor: editorSurface.panel }}>
      <ChunkTimeline manifest={manifest} active={playback.active} select={playback.selectChunk}
        playhead={playback.globalPosition} seek={playback.scrub} />
      <Typography variant="caption" color="text.secondary" sx={{ display: "block", mt: 1 }}>
        Click the ruler to scrub · Space plays or pauses · Arrow keys step 1s, with Shift 5s
      </Typography>
      {manifest.chunks.some(item => item.status !== "ready") && <Alert severity="info" sx={{ mt: 1.5 }}>
        A clip is being regenerated. The current version keeps playing until the replacement is verified.
      </Alert>}
    </Paper>

    <Paper variant="outlined" sx={{ p: { xs: 2, md: 2.5 }, minWidth: 0 }}>
      <Stack direction={{ xs: "column", md: "row" }} spacing={2} sx={{ alignItems: { md: "center" }, justifyContent: "space-between" }}>
        <Box>
          <Typography variant="subtitle1">Export</Typography>
          <Typography variant="body2" color="text.secondary">
            {manifest.movie_url
              ? "Your clips are combined into one movie. The original clips remain available."
              : "Your clips are saved separately. Combining is optional — “Play all” already plays them in order."}
          </Typography>
        </Box>
        {manifest.movie_url
          ? <Button variant="contained" component="a" href={manifest.movie_url} download="movie.mp4">Download movie</Button>
          : <Button variant="contained" disabled={combine.isPending} onClick={() => combine.mutate()}>
              {combine.isPending ? "Combining videos…" : "Combine into one movie"}
            </Button>}
      </Stack>
      {combine.isError && <Alert severity="error" sx={{ mt: 2 }}>Unable to combine videos. Your saved clips are still available. Retry combining or refresh the timeline.{combine.error instanceof ApiError ? ` ${combine.error.message}` : ""}</Alert>}
      <Divider sx={{ my: 2 }} />
      <Stack direction="row" spacing={1} sx={{ flexWrap: "wrap", gap: 1, alignItems: "center" }}>
        <Typography variant="caption" color="text.secondary">Download clip</Typography>
        {manifest.chunks.map(item => <Button key={item.id} size="small" variant="outlined" component="a"
          href={item.url} download={`clip-${item.sequence}.mp4`} sx={{ minHeight: 32 }}>{item.sequence}</Button>)}
      </Stack>
    </Paper>
  </Stack>;
}

/** Compose owned Ready playback without issuing any generation commands. */
export function TimelinePage({ id, initial }: { id: string; initial?: Production }) {
  const production = useProduction(id, initial);
  const attempt = production.data?.status === "ready" ? production.data.attempt_id : undefined;
  const timeline = useTimeline(id, attempt);
  return <Stack spacing={2.5} sx={{ minWidth: 0 }}>
    <Stack direction="row" spacing={1}>
      <Button component={NextLink} href={`/projects/${id}`}>← Back to project</Button>
      <Button component={NextLink} href="/projects">All projects</Button>
    </Stack>
    <Stack direction={{ xs: "column", sm: "row" }} spacing={1} sx={{ alignItems: { sm: "baseline" }, justifyContent: "space-between" }}>
      <Box>
        <Typography variant="h4" component="h1">Video timeline</Typography>
        <Typography color="text.secondary">Play a single clip or the whole movie, and review the script behind every shot.</Typography>
      </Box>
      {timeline.data && <Chip variant="outlined" label={`${timeline.data.chunks.length} clips · ${timecode(Number(timeline.data.duration_text))}`} />}
    </Stack>
    {production.isPending || (attempt && timeline.isPending) ? <CircularProgress aria-label="Loading timeline" /> :
      production.isError || timeline.isError ? <Alert severity="error">Unable to load the timeline. <Button onClick={() => { void production.refetch(); void timeline.refetch(); }}>Refresh</Button></Alert> :
      timeline.data ? <Editor key={`${timeline.data.attempt_id}:${timeline.data.movie_url ?? "separate"}`} manifest={timeline.data} /> : <Alert severity="info">Your timeline will be available once video creation is ready.</Alert>}
  </Stack>;
}
