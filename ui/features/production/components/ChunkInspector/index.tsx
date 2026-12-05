"use client";
import { useEffect, useState } from "react";
import {
  Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent,
  DialogContentText, DialogTitle, Divider, Paper, Stack, TextField, Typography,
} from "@mui/material";
import { MdAutorenew, MdEdit } from "react-icons/md";
import type { ChunkScript, TimelineChunk } from "../../models/timeline";
import { timecode } from "../VideoPreview";
import { useRegenerateChunk, useSaveChunkScript } from "../../queries/production";
import { ApiError } from "@/lib/http/client";

/** Add the server's own explanation to a fixed sentence, when it sent one. */
function reason(error: unknown) {
  return error instanceof ApiError ? ` ${error.message}` : "";
}

const SECTIONS: { key: keyof ChunkScript; label: string; rows: number }[] = [
  { key: "scene_description", label: "Scene description", rows: 4 },
  { key: "script", label: "Spoken script", rows: 3 },
  { key: "opening_continuity", label: "Opening continuity", rows: 2 },
  { key: "starting_state", label: "Starting state", rows: 2 },
  { key: "continuation_action", label: "Continuation action", rows: 2 },
  { key: "completed_action", label: "Already completed", rows: 2 },
  { key: "forbidden_repetition", label: "Must not repeat", rows: 2 },
  { key: "ending_continuity", label: "Ending continuity", rows: 2 },
  { key: "transition_to_next", label: "Transition to next", rows: 2 },
];

/** Flatten a stored script into the editable string fields of the form. */
function draftOf(script: ChunkScript | null) {
  return Object.fromEntries(SECTIONS.map(section => [section.key, script?.[section.key] ?? ""])) as Record<string, string>;
}

/** Inspect one clip's storyboard, edit it, and regenerate just that clip. */
export function ChunkInspector({ chunk, count, projectId, attemptId, last }: {
  chunk: TimelineChunk; count: number; projectId: string; attemptId: string; last: boolean;
}) {
  const script = chunk.script;
  const [editing, setEditing] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [draft, setDraft] = useState(() => draftOf(script));
  const save = useSaveChunkScript(projectId, attemptId);
  const regenerate = useRegenerateChunk(projectId, attemptId);
  const busy = chunk.status !== "ready";

  useEffect(() => { setEditing(false); setDraft(draftOf(chunk.script)); }, [chunk.id, chunk.script]);

  const submitScript = () => save.mutate(
    { chunk: chunk.id, script: { ...draft, characters: script?.characters ?? [], story_mode: script?.story_mode ?? "", language: script?.language ?? "" } },
    { onSuccess: () => setEditing(false) },
  );

  /** Ask the player for the clip's real shape so the replacement matches it. */
  const startRegenerate = () => {
    const video = document.querySelector<HTMLVideoElement>('video[aria-label="Video preview"]');
    const ratio = video && video.videoWidth && video.videoHeight ? video.videoWidth / video.videoHeight : 16 / 9;
    const aspectRatio = ratio < 0.9 ? "9:16" : ratio < 1.2 ? "1:1" : "16:9";
    regenerate.mutate({ chunk: chunk.id, aspectRatio }, { onSuccess: () => setConfirming(false) });
  };

  return <Paper variant="outlined" sx={{ p: { xs: 2, md: 2.5 }, minWidth: 0, height: "100%" }}>
    <Stack spacing={2} sx={{ minWidth: 0 }}>
      <Stack direction="row" spacing={1} sx={{ justifyContent: "space-between", alignItems: "flex-start" }}>
        <Box>
          <Typography variant="overline" color="text.secondary">Clip details</Typography>
          <Typography variant="h6">Clip {chunk.sequence} of {count}</Typography>
          <Typography variant="body2" color="text.secondary" sx={{ fontVariantNumeric: "tabular-nums" }}>
            {timecode(Number(chunk.start_text))} – {timecode(Number(chunk.end_text))} · {Number(chunk.duration_text).toFixed(2)}s
          </Typography>
        </Box>
        {busy && <Chip size="small" color="primary" variant="outlined" icon={<CircularProgress size={12} />} label="Regenerating" />}
      </Stack>

      <Stack direction="row" sx={{ flexWrap: "wrap", gap: 0.5 }}>
        {script?.story_mode && <Chip size="small" label={script.story_mode} />}
        {script?.language && <Chip size="small" variant="outlined" label={script.language} />}
        {script?.characters.map(name => <Chip key={name} size="small" variant="outlined" label={name} />)}
      </Stack>

      {chunk.error && <Alert severity="warning" onClose={undefined}>{chunk.error}</Alert>}
      {save.isError && <Alert severity="error">The script could not be saved.{reason(save.error)}</Alert>}
      {regenerate.isError && <Alert severity="error">
        This clip could not be queued for regeneration.{reason(regenerate.error)}
      </Alert>}

      {!script ? <Stack spacing={2}>
        <Alert severity="info">
          No storyboard was recorded for this clip, so it cannot be edited or regenerated.
          Videos created before script provenance was added show only their timing.
        </Alert>
        <Divider flexItem />
        <Stack spacing={1}>
          {[["Position", `Clip ${chunk.sequence} of ${count}`],
            ["Starts at", timecode(Number(chunk.start_text))],
            ["Ends at", timecode(Number(chunk.end_text))],
            ["Duration", `${Number(chunk.duration_text).toFixed(2)}s`]].map(([label, value]) =>
            <Stack key={label} direction="row" sx={{ justifyContent: "space-between" }}>
              <Typography variant="body2" color="text.secondary">{label}</Typography>
              <Typography variant="body2" sx={{ fontVariantNumeric: "tabular-nums" }}>{value}</Typography>
            </Stack>)}
        </Stack>
        <Button size="small" variant="outlined" component="a" href={chunk.url}
          download={`clip-${chunk.sequence}.mp4`} sx={{ alignSelf: "flex-start" }}>Download this clip</Button>
      </Stack> : editing ? <Stack spacing={1.5}>
        {SECTIONS.map(section => <TextField key={section.key} label={section.label} multiline minRows={section.rows}
          size="small" fullWidth value={draft[section.key]} disabled={save.isPending}
          onChange={event => setDraft(current => ({ ...current, [section.key]: event.target.value }))} />)}
        <Stack direction="row" spacing={1}>
          <Button variant="contained" size="small" disabled={save.isPending || !draft.scene_description.trim()}
            onClick={submitScript}>{save.isPending ? "Saving…" : "Save script"}</Button>
          <Button size="small" disabled={save.isPending} onClick={() => { setDraft(draftOf(script)); setEditing(false); }}>Cancel</Button>
        </Stack>
      </Stack> : <Stack spacing={1.5}>
        <Stack direction="row" spacing={1}>
          <Button size="small" variant="outlined" startIcon={<MdEdit />} disabled={busy}
            onClick={() => setEditing(true)}>Edit script</Button>
          <Button size="small" variant="contained" startIcon={<MdAutorenew />} disabled={busy || regenerate.isPending}
            onClick={() => setConfirming(true)}>Regenerate clip</Button>
        </Stack>
        <Stack spacing={1.5} sx={{ maxHeight: { md: "38vh" }, overflowY: "auto", pr: 0.5 }}>
          {SECTIONS.filter(section => script[section.key]).map(section => <Box key={section.key}>
            <Typography variant="caption" color="text.secondary" sx={{ textTransform: "uppercase", letterSpacing: 0.6 }}>{section.label}</Typography>
            <Typography variant="body2" sx={{ whiteSpace: "pre-wrap", fontStyle: section.key === "script" ? "italic" : "normal" }}>
              {String(script[section.key])}
            </Typography>
          </Box>)}
        </Stack>
      </Stack>}
    </Stack>

    <Dialog open={confirming} onClose={() => setConfirming(false)}>
      <DialogTitle>Regenerate clip {chunk.sequence}?</DialogTitle>
      <DialogContent>
        <DialogContentText component="div">
          This creates a new paid video generation from the saved script. Your current clip stays
          playable until the replacement is verified.
          <Box component="ul" sx={{ pl: 2.5, mt: 1.5, mb: 0 }}>
            <li>The replacement must match {Number(chunk.duration_text).toFixed(2)}s, or it is discarded and nothing changes.</li>
            {!last && <li>The cut into clip {chunk.sequence + 1} may jump, because that clip continues from the current version of this one.</li>}
            <li>Any combined movie is removed, so you will need to combine again.</li>
          </Box>
        </DialogContentText>
      </DialogContent>
      <DialogActions>
        <Button onClick={() => setConfirming(false)}>Cancel</Button>
        <Button variant="contained" disabled={regenerate.isPending} onClick={startRegenerate}>
          {regenerate.isPending ? "Starting…" : "Regenerate"}
        </Button>
      </DialogActions>
    </Dialog>
  </Paper>;
}
