import type { ResendValues } from "./types";
export function toPayload(values: ResendValues) { return values.email; }
