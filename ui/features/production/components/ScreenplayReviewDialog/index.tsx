"use client";
import { Alert, Button, Dialog, DialogContent, DialogTitle, Typography } from "@mui/material";
import { useReview } from "../../queries/production";
import { ScreenplayReviewForm } from "../ScreenplayReviewForm";
import { MarkdownContent } from "@/components/MarkdownContent";
export function ScreenplayReviewDialog({ project, attempt, open, onClose }: { project: string; attempt: string; open: boolean; onClose: () => void }) {
 const query = useReview(project, attempt, open);
 return <Dialog open={open} onClose={onClose} fullWidth maxWidth="md" aria-labelledby="screenplay-title"><DialogTitle id="screenplay-title">Review screenplay</DialogTitle><DialogContent>
  {query.error && <Alert severity="error">{query.error.message}</Alert>}
  {query.isPending && <Typography role="status">Loading screenplay…</Typography>}
  {query.data && <><Typography variant="caption" color="text.secondary">Version {query.data.version}</Typography><MarkdownContent>{query.data.screenplay}</MarkdownContent>{query.data.decision === "pending" ? <ScreenplayReviewForm key={query.data.id} project={project} review={query.data} onComplete={onClose} /> : <Alert severity="info">This version has already been reviewed. Refresh to see the latest screenplay.</Alert>}</>}
  <Button onClick={onClose} sx={{ mt: 2 }}>Close review</Button>
 </DialogContent></Dialog>;
}
