import type { LoginValues } from "./types";
export function toPayload(values: LoginValues) { return { email: values.email, password: values.password }; }
