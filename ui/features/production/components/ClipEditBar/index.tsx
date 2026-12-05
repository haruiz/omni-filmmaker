"use client";
import { useState } from "react";
import { Alert, Box, Button, CircularProgress, Stack, TextField, Typography } from "@mui/material";
import { MdAutoFixHigh } from "react-icons/md";
import { useRegenerateChunk } from "../../queries/production";
import { ApiError } from "@/lib/http/client";
import type { TimelineChunk } from "../../models/timeline";

/** Read the clip's real shape from the player so the edit keeps its framing. */
function aspectOf() {
  const video = document.querySelector<HTMLVideoElement>('video[aria-label="Video preview"]');
  const ratio = video && video.videoWidth && video.videoHeight ? video.videoWidth / video.videoHeight : 16 / 9;
  return ratio < 0.9 ? "9:16" : ratio < 1.2 ? "1:1" : "16:9";
}

/** Apply a written edit to the clip under the playhead, in place. */
export function ClipEditBar({ chunk, projectId, attemptId }: {
  chunk: TimelineChunk; projectId: string; attemptId: string;
}) {
  const [instruction, setInstruction] = useState("");
  const edit = useRegenerateChunk(projectId, attemptId);
  const busy = chunk.status !== "ready";
  const ready = instruction.trim().length > 2 && !busy && !edit.isPending;

  const apply = () => {
    if (!ready) return;
    edit.mutate({ chunk: chunk.id, aspectRatio: aspectOf(), instruction: instruction.trim() },
      { onSuccess: () => setInstruction("") });
  };

  return <Stack spacing={1} sx={{ pt: 0.5 }}>
    <Stack direction={{ xs: "column", sm: "row" }} spacing={1} sx={{ alignItems: { sm: "flex-start" } }}>
      <TextField
        fullWidth size="small" multiline maxRows={3} value={instruction} disabled={busy || edit.isPending}
        onChange={event => setInstruction(event.target.value)}
        onKeyDown={event => { if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) { event.preventDefault(); apply(); } }}
        label={`Edit clip ${chunk.sequence}`}
        placeholder="Describe the change — for example, make the lighting warmer at sunset"
        slotProps={{ htmlInput: { maxLength: 2000, "aria-describedby": "clip-edit-help" } }}
      />
      <Button variant="contained" onClick={apply} disabled={!ready} sx={{ minWidth: 116, whiteSpace: "nowrap" }}
        startIcon={edit.isPending ? <CircularProgress size={16} color="inherit" /> : <MdAutoFixHigh />}>
        {edit.isPending ? "Applying…" : "Apply"}
      </Button>
    </Stack>
    <Typography id="clip-edit-help" variant="caption" color="text.secondary">
      {busy
        ? "This clip is being replaced. The current version keeps playing until the new one is verified."
        : `Edits only clip ${chunk.sequence} (${Number(chunk.duration_text).toFixed(2)}s) as a new paid generation. `
          + "A result of a different length is discarded. ⌘/Ctrl + Enter applies."}
    </Typography>
    {edit.isError && <Alert severity="error">
      {"This edit could not be started. Your clip is unchanged."}
      {edit.error instanceof ApiError ? ` ${edit.error.message}` : ""}
    </Alert>}
    {chunk.error && <Alert severity="warning">{chunk.error}</Alert>}
    <Box />
  </Stack>;
}
