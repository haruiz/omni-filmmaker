"use client";
import { useEffect, useState } from "react";
import { Alert, Chip, Stack, Typography } from "@mui/material";
import { needsPolling, type Production } from "../../models/production";
/** Distinguish confirmed production state from an overdue successful refresh. */
export function ProductionStatus({ value, confirmedAt = 0 }: { value?: Production; confirmedAt?: number }) {
  const [clock, setClock] = useState(0);
  const pending = needsPolling(value);
  useEffect(() => { if (!pending) return; const timer = window.setInterval(() => setClock(Date.now()), 1000); return () => clearInterval(timer); }, [pending]);
  const label = value?.status === "failed" && value.outcome_unresolved ? "Failed — outcome unresolved" : value?.status.replaceAll("_", " ") || "Draft";
  return <Stack spacing={1}>
    <Chip label={label} variant="outlined" size="small" sx={{ alignSelf: "start" }} />
    {value && value.status !== "not_started" && value.total_chunks !== null && <Typography variant="caption">{value.completed_chunks} / {value.total_chunks} chunks saved</Typography>}
    {pending && clock - confirmedAt >= 6000 && <Alert severity="warning">Status may be stale. Last confirmed: {confirmedAt ? new Date(confirmedAt).toLocaleTimeString() : "not yet available"}.</Alert>}
  </Stack>;
}
