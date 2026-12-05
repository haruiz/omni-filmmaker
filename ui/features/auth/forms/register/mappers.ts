import type { RegisterValues } from "./types";
export function toPayload(values: RegisterValues) { return { email: values.email, password: values.password }; }
