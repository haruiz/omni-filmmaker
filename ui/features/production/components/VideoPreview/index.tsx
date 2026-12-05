"use client";
import { Alert, Box, Button, Chip, Divider, IconButton, Stack, Tooltip, Typography } from "@mui/material";
import { MdFastForward, MdFastRewind, MdPause, MdPlayArrow, MdSkipPrevious } from "react-icons/md";
import type { useTimelinePlayback } from "../../hooks/useTimelinePlayback";
import type { Timeline } from "../../models/timeline";
type Playback = ReturnType<typeof useTimelinePlayback>;

/** Render seconds as m:ss.d so long movies stay readable on the transport. */
export function timecode(seconds: number) {
  const safe = Number.isFinite(seconds) && seconds > 0 ? seconds : 0;
  return `${Math.floor(safe / 60)}:${(safe % 60).toFixed(1).padStart(4, "0")}`;
}

/** Whole-second timecode for dense ruler labels. */
export function ticktime(seconds: number) {
  const safe = Number.isFinite(seconds) && seconds > 0 ? Math.round(seconds) : 0;
  return `${Math.floor(safe / 60)}:${String(safe % 60).padStart(2, "0")}`;
}

const readout = { fontVariantNumeric: "tabular-nums", fontFamily: "var(--font-geist-mono), monospace" } as const;

/** Program monitor: one accessible video stage plus a transport bar. */
export function VideoPreview({ manifest, playback }: { manifest: Timeline; playback: Playback }) {
  const { attachVideo, events, error, retry, buffering, playing, mode, active, position,
    globalPosition, duration, total, toggle, seek, selectChunk, playAll } = playback;
  const step = { width: 38, height: 38, flexShrink: 0 } as const;
  const scale = mode === "all" ? total : duration;
  const head = mode === "all" ? globalPosition : position;
  return <Stack spacing={1.5}>
    <Box sx={{ position: "relative", bgcolor: "#000", borderRadius: 1.5, overflow: "hidden", border: 1, borderColor: "divider" }}>
      <Box sx={{ aspectRatio: "16/9", display: "grid", placeItems: "center" }}>
        <video ref={attachVideo} controls playsInline preload="metadata" aria-label="Video preview"
          style={{ width: "100%", maxHeight: "58vh", display: "block" }} {...events} />
      </Box>
      <Stack direction="row" spacing={1} aria-hidden sx={{
        position: "absolute", top: 8, left: 8, right: 8, alignItems: "center", pointerEvents: "none",
      }}>
        <Chip size="small" label={mode === "all" ? (manifest.movie_url ? "PROGRAM" : "SEQUENCE") : "CLIP"}
          sx={{ height: 22, bgcolor: "rgba(0,0,0,0.65)", color: "primary.main", border: 1, borderColor: "primary.main", fontSize: 10, letterSpacing: ".08em" }} />
        <Box sx={{ flexGrow: 1 }} />
        <Typography sx={{ ...readout, fontSize: 12, px: 1, py: 0.25, borderRadius: 0.75, bgcolor: "rgba(0,0,0,0.65)", color: "#e7edf3" }}>
          {timecode(head)} / {timecode(scale)}
        </Typography>
      </Stack>
    </Box>

    {error && <Alert severity="error" action={<Button onClick={retry}>Retry playback</Button>}>The video could not be loaded.</Alert>}

    <Stack direction="row" spacing={0.5} sx={{ alignItems: "center", flexWrap: "wrap", gap: 0.5 }}>
      <Tooltip title="Go to start"><span>
        <IconButton aria-label="Go to start" onClick={() => seek(0)} sx={step}><MdSkipPrevious size={20} /></IconButton>
      </span></Tooltip>
      <Tooltip title="Previous clip"><span>
        <IconButton aria-label="Previous clip" disabled={active <= 0} onClick={() => selectChunk(active - 1)} sx={step}><MdFastRewind size={20} /></IconButton>
      </span></Tooltip>
      <Tooltip title={playing ? "Pause (space)" : "Play (space)"}>
        <IconButton aria-label={playing ? "Pause" : "Play"} onClick={toggle} sx={{
          width: 46, height: 46, flexShrink: 0, bgcolor: "primary.main", color: "primary.contrastText",
          "&:hover": { bgcolor: "primary.light" },
        }}>{playing ? <MdPause size={24} /> : <MdPlayArrow size={26} />}</IconButton>
      </Tooltip>
      <Tooltip title="Next clip"><span>
        <IconButton aria-label="Next clip" disabled={active >= manifest.chunks.length - 1} onClick={() => selectChunk(active + 1)} sx={step}><MdFastForward size={20} /></IconButton>
      </span></Tooltip>
      <Divider orientation="vertical" flexItem sx={{ mx: 1 }} />
      <Button size="small" variant={mode === "all" ? "contained" : "outlined"} onClick={playAll}
        sx={{ minHeight: 34 }}>Play all</Button>
      <Typography variant="body2" sx={{ ...readout, ml: 1 }}>{timecode(head)}</Typography>
      <Box sx={{ flexGrow: 1 }} />
      <Typography role="status" variant="caption" color="text.secondary">
        {buffering ? "Buffering…" : `Clip ${active + 1} of ${manifest.chunks.length}`}
      </Typography>
    </Stack>
  </Stack>;
}
