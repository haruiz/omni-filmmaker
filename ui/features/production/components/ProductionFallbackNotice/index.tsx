import { Alert } from "@mui/material";
import type { Attempt } from "../../models/production";
/** Display escaped provenance from durable project detail records. */
export function ProductionFallbackNotice({ notice }: { notice: Attempt["fallbacks"][number] }) {
  return <Alert severity="info">Chunk {notice.chunk_sequence} used {notice.fallback_generation_path.replaceAll("_", " ")} instead of {notice.original_generation_path.replaceAll("_", " ")}: {notice.reason}</Alert>;
}
