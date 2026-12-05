"use client";
import { useCallback, useRef } from "react";
import { Box, ButtonBase, Stack, Typography } from "@mui/material";
import type { Timeline } from "../../models/timeline";
import { ticktime, timecode } from "../VideoPreview";
import { editorSurface } from "@/theme";

/** Choose a tick spacing that leaves room for a readable label at each tick. */
function tickStep(total: number) {
  return [1, 2, 5, 10, 15, 30, 60, 120, 300].find(step => total / step <= 8) ?? 600;
}

/** Scrubbable clip track with a time ruler and playhead, like an NLE sequence.
 *
 * Clip widths follow real durations, so the track reads as the movie itself.
 * Clicking or dragging the ruler seeks; clicking a clip selects it.
 */
export function ChunkTimeline({ manifest, active, select, playhead, seek }: {
  manifest: Timeline; active: number; select: (index: number) => void;
  playhead: number; seek?: (seconds: number) => void;
}) {
  const total = Number(manifest.duration_text) || 1;
  const track = useRef<HTMLDivElement>(null);
  const step = tickStep(total);
  const ticks = Array.from({ length: Math.floor(total / step) + 1 }, (_, index) => index * step);
  if (total - ticks[ticks.length - 1] > step / 2) ticks.push(total);

  const scrubTo = useCallback((clientX: number) => {
    const bounds = track.current?.getBoundingClientRect();
    if (!bounds || !seek || bounds.width === 0) return;
    seek(Math.max(0, Math.min(1, (clientX - bounds.left) / bounds.width)) * total);
  }, [seek, total]);

  const startScrub = (event: React.PointerEvent) => {
    if (!seek) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    scrubTo(event.clientX);
  };

  return <Box sx={{ minWidth: 0 }}>
    <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "baseline", mb: 0.75 }}>
      <Typography variant="overline" color="text.secondary">Sequence · {manifest.chunks.length} clips</Typography>
      <Typography variant="caption" color="text.secondary" sx={{ fontVariantNumeric: "tabular-nums" }}>
        {timecode(playhead)} / {timecode(total)}
      </Typography>
    </Stack>

    <Box sx={{ position: "relative", borderRadius: 1.5, border: 1, borderColor: "divider", bgcolor: editorSurface.canvas, p: 1 }}>
      <Box
        onPointerDown={startScrub}
        onPointerMove={event => { if (event.buttons === 1) scrubTo(event.clientX); }}
        sx={{ height: 22, position: "relative", cursor: seek ? "col-resize" : "default", userSelect: "none" }}
        aria-hidden
      >
        {ticks.map((tick, order) => {
          // Keep the first and last labels inside the track instead of clipping them.
          const anchor = order === 0 ? "translateX(0)" : tick >= total - step / 2 ? "translateX(-100%)" : "translateX(-50%)";
          return <Box key={tick} sx={{ position: "absolute", left: `${(tick / total) * 100}%`, top: 0, bottom: 0 }}>
            <Box sx={{ width: "1px", height: 7, bgcolor: "divider" }} />
            <Typography component="span" sx={{
              position: "absolute", top: 8, left: 0, transform: anchor, whiteSpace: "nowrap",
              fontSize: 10, color: "text.secondary", fontVariantNumeric: "tabular-nums", lineHeight: 1.4,
            }}>{ticktime(tick)}</Typography>
          </Box>;
        })}
      </Box>

      <Box ref={track} sx={{ position: "relative" }}>
        <Stack direction="row" spacing={0.25} aria-label="Video clips" sx={{ minWidth: 0 }}>
          {manifest.chunks.map((chunk, index) => {
            const selected = active === index;
            const share = Number(chunk.duration_text) / total;
            const progress = selected ? Math.max(0, Math.min(1, (playhead - Number(chunk.start_text)) / Number(chunk.duration_text))) : 0;
            return <ButtonBase key={chunk.id} onClick={() => select(index)} aria-pressed={selected}
              aria-label={`Clip ${chunk.sequence}, ${Number(chunk.duration_text).toFixed(1)} seconds`}
              sx={{
                flex: `${share} 1 0`, minWidth: 8, height: 64, borderRadius: 1, position: "relative", overflow: "hidden",
                alignItems: "stretch", justifyContent: "flex-start", textAlign: "left",
                border: 1, borderColor: selected ? "primary.main" : editorSurface.line,
                bgcolor: selected ? "action.selected" : editorSurface.raised,
                boxShadow: selected ? theme => `inset 0 0 0 1px ${theme.palette.primary.main}` : "none",
                transition: "background-color 120ms, border-color 120ms",
                "&:hover": { bgcolor: selected ? "action.selected" : "action.hover" },
              }}>
              <Box aria-hidden sx={{ position: "absolute", inset: 0, width: `${progress * 100}%`, bgcolor: "primary.main", opacity: 0.14 }} />
              <Box aria-hidden sx={{ width: 3, bgcolor: selected ? "primary.main" : "text.secondary", opacity: selected ? 1 : 0.35, flexShrink: 0 }} />
              <Stack sx={{ px: 1, py: 0.75, minWidth: 0, justifyContent: "space-between", zIndex: 1 }}>
                <Typography variant="caption" sx={{ fontWeight: 700, lineHeight: 1.2 }} noWrap>Clip {chunk.sequence}</Typography>
                <Typography variant="caption" color="text.secondary" sx={{ fontVariantNumeric: "tabular-nums", fontSize: 10 }} noWrap>
                  {Number(chunk.duration_text).toFixed(2)}s
                </Typography>
              </Stack>
            </ButtonBase>;
          })}
        </Stack>
        <Box aria-hidden sx={{
          position: "absolute", top: -24, bottom: -2, width: "2px", bgcolor: "error.main", pointerEvents: "none",
          left: `${Math.min(100, Math.max(0, (playhead / total) * 100))}%`,
          "&::before": { content: '""', position: "absolute", top: 0, left: -4, width: 10, height: 10, bgcolor: "error.main", clipPath: "polygon(0 0, 100% 0, 50% 100%)" },
        }} />
      </Box>
    </Box>
  </Box>;
}
