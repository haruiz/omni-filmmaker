"use client";
import { useState } from "react";
import NextLink from "next/link";
import { Alert, Button, Checkbox, Dialog, DialogTitle, DialogContent, DialogActions, FormControlLabel, Stack, Typography } from "@mui/material";
import type { Production } from "../../models/production";
import { useClearRetry, useCreateVideo, useRetryVideo } from "../../queries/production";
export function ProductionActions({ project, value, onReview }: { project: string; value?: Production; onReview?: () => void }) {
 const clear = useClearRetry();
 const create = useCreateVideo(), retry = useRetryVideo(), [keys] = useState(() => new Map<string, string>());
 const commandKey = () => { const intent = value?.attempt_id || "start"; if (!keys.has(intent)) keys.set(intent, crypto.randomUUID()); return keys.get(intent)!; };
 const [confirm, setConfirm] = useState(false), [acknowledged, setAcknowledged] = useState(false);
 const pending = create.isPending || retry.isPending || clear.isPending;
 return <Stack spacing={1}>
  {(!value || value.status === "not_started") && <Button variant="contained" disabled={pending} onClick={() => create.mutate({ id: project, key: commandKey() })}>{pending ? "Requesting video…" : "Create video"}</Button>}
  {value?.status === "needs_approval" && (onReview ? <Button variant="contained" onClick={onReview}>Review screenplay</Button> : <Button component={NextLink} href={`/projects/${project}?review=1`} variant="contained">Review screenplay</Button>)}
  {value?.status === "failed" && <Button variant="outlined" disabled={!value.retry_allowed || pending} onClick={() => retry.mutate({ id: project, attempt: value.attempt_id, key: commandKey() })}>{pending ? "Requesting retry…" : "Retry creation"}</Button>}
  {value?.status === "failed" && value.outcome_unresolved && <Button color="warning" disabled={pending} onClick={() => {setAcknowledged(false);setConfirm(true);}}>Review retry options</Button>}
  <Dialog open={confirm && value?.status === "failed" && value.outcome_unresolved} onClose={pending ? undefined : () => setConfirm(false)} aria-labelledby="retry-risk-title">
    <DialogTitle id="retry-risk-title">Retry with an unknown generation outcome?</DialogTitle>
    <DialogContent><Stack spacing={2}>
      <Typography>Google may still finish or charge for the previous request. You can keep waiting and refresh status, or start a new attempt.</Typography>
      <Typography>Saved chunks and previous attempts are kept. This starts the entire video again, with a new screenplay review; it does not resume from the failed chunk.</Typography>
      <FormControlLabel control={<Checkbox checked={acknowledged} disabled={pending} onChange={event=>setAcknowledged(event.target.checked)}/>} label="I accept possible duplicate generation and additional charges."/>
      {retry.error && <Alert severity="error">{retry.error.message}</Alert>}
    </Stack></DialogContent>
    <DialogActions><Button disabled={pending} onClick={()=>setConfirm(false)}>Keep waiting</Button><Button color="warning" variant="contained" disabled={!acknowledged || pending} onClick={()=>{if(value?.attempt_id)retry.mutate({id:project,attempt:value.attempt_id,key:commandKey(),acknowledgeDuplicateRisk:true},{onSuccess:()=>setConfirm(false)});}}>{pending?"Requesting retry…":"Start new attempt"}</Button></DialogActions>
  </Dialog>
  {value?.status === "failed" && <><Button disabled={pending || !value.retry_allowed} onClick={()=>clear.mutate({id:project,attempt:value.attempt_id},{onSuccess:()=>{keys.clear();create.reset();retry.reset();}})}>{clear.isPending?"Clearing…":"Clear retry and delete videos"}</Button><Typography variant="caption">Clearing deletes this attempt’s generated videos and chunks, then returns to Create video. Your reference image and project inputs are kept.</Typography></>}
  {clear.error && <Alert severity="error">{clear.error.message}</Alert>}
  {value?.status === "ready" && <Button component={NextLink} href={`/projects/${project}/timeline`} variant="contained">Open timeline</Button>}
  {(value?.status === "queued" || value?.status === "processing") && <Button disabled>Creation in progress</Button>}
  {(create.error || retry.error) && <Alert severity="error">{(create.error || retry.error)?.message}</Alert>}
 </Stack>;
}
