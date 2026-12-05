import type { VerifyEmailValues } from "./types";
export function toPayload(values: VerifyEmailValues) { return values.token; }
