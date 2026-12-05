"use client";
import { ProductionFallbackNotice } from "../ProductionFallbackNotice";
import { useEffect, useState } from "react";
import { Alert, Button, Chip, LinearProgress, Paper, Stack, Typography } from "@mui/material";
import { useProduction } from "../../queries/production";
import { needsPolling } from "../../models/production";
import { ProductionActions } from "../ProductionActions";
import { ScreenplayReviewDialog } from "../ScreenplayReviewDialog";
export function ProductionPanel({ project }: { project: string }) {
 const query = useProduction(project), value = query.data;
 const [review, setReview] = useState<boolean | null>(null), [clock, setClock] = useState(0);
 useEffect(() => { const timer = window.setInterval(() => setClock(Date.now()), 1000); return () => window.clearInterval(timer); }, []);

 const pending = needsPolling(value), stale = pending && clock - query.dataUpdatedAt >= 6000;
 const label = value?.status === "failed" && value.outcome_unresolved ? "Failed — outcome unresolved" : value?.status.replaceAll("_", " ") || "Loading production";
 return <Paper sx={{ p: 3 }}><Stack spacing={2}>
  <Stack direction="row" sx={{ justifyContent: "space-between" }}><Typography variant="h6" component="h2">Video production</Typography><Chip label={label} variant="outlined" /></Stack>
  {(value?.status === "processing" || value?.status === "queued") && <><LinearProgress aria-label="Video creation progress" /><Typography color="text.secondary">{value.stage || "Queued"}{value.total_chunks !== null ? ` · ${value.completed_chunks} / ${value.total_chunks} chunks saved` : ""}</Typography></>}
  {value?.status === "failed" && <Alert severity="error"><Typography>{value.error?.message || "Video creation failed."}</Typography>{value.error?.stage && <Typography variant="body2" sx={{ mt: 1 }}>Stage: {value.error.stage}</Typography>}{value.outcome_unresolved && <Typography variant="body2" sx={{ mt: 1 }}>Checking whether previous generation finished. You can wait, refresh status, or review retry options to start a new attempt after accepting possible duplicate charges.</Typography>}</Alert>}
  {(query.error || stale) && <Alert severity="warning">Status may be stale. Last confirmed: {query.dataUpdatedAt ? new Date(query.dataUpdatedAt).toLocaleTimeString() : "not yet available"}.</Alert>}
  {value && <ProductionActions project={project} value={value} onReview={() => setReview(true)} />}
  <Button onClick={() => query.refetch()} disabled={query.isFetching} size="small" sx={{ alignSelf: "start" }}>Refresh status</Button>
  {value && value.status !== "not_started" && value.fallbacks.map(f => <ProductionFallbackNotice key={f.id} notice={f} />)}
  {value?.status === "needs_approval" && <ScreenplayReviewDialog project={project} attempt={value.attempt_id} open={review ?? (typeof window !== "undefined" && new URLSearchParams(window.location.search).has("review"))} onClose={() => setReview(false)} />}
 </Stack></Paper>;
}
