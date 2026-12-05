import { z } from "zod";
export const verifyEmailSchema = z.object({ token: z.string().min(1, "This field is required.").max(256) });
