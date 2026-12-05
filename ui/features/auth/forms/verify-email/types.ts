import { z } from "zod";
import { verifyEmailSchema } from "./schema";
export type VerifyEmailValues = z.infer<typeof verifyEmailSchema>;
