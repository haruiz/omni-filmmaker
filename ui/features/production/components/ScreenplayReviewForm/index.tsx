"use client";
import { Alert, Button, FormControlLabel, Radio, RadioGroup, Stack, TextField } from "@mui/material";
import type { Review } from "../../models/production";
import { useScreenplayReviewForm } from "../../forms/screenplay-review";
export function ScreenplayReviewForm({ project, review, onComplete }: { project: string; review: Review; onComplete: () => void }) {
  const { form, submit, mutation } = useScreenplayReviewForm(project, review, onComplete);
  const decision = form.watch("decision");
  return <Stack component="form" onSubmit={submit} spacing={2} noValidate>
    <RadioGroup value={decision} onChange={(_, value) => { form.setValue("decision", value as "approve" | "revise"); form.setValue("feedback", ""); }} aria-label="Screenplay decision"><FormControlLabel value="approve" control={<Radio />} label="Approve this screenplay" /><FormControlLabel value="revise" control={<Radio />} label="Request changes" /></RadioGroup>
    {decision === "revise" && <TextField label="Revision notes" multiline minRows={3} {...form.register("feedback")} error={!!form.formState.errors.feedback} helperText={form.formState.errors.feedback?.message || "Describe what should change. Your saved creative settings will be preserved."} />}
    {mutation.error && <Alert severity="error">{mutation.error.message}</Alert>}
    <Button type="submit" variant="contained" disabled={mutation.isPending}>{mutation.isPending ? "Saving decision…" : decision === "approve" ? "Approve and create video" : "Request revision"}</Button>
  </Stack>;
}
