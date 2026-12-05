import { z } from "zod";
export const registerSchema = z.object({ email: z.string().trim().email("Enter a valid email address."),password: z.string().min(15, "Use at least 15 characters.").max(128) });
