import { z } from "zod";
import { resendSchema } from "./schema";
export type ResendValues = z.infer<typeof resendSchema>;
