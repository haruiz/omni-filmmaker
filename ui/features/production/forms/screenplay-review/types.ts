import type { z } from "zod";
import type { reviewFormSchema } from "./schema";
export type ReviewFormValues = z.infer<typeof reviewFormSchema>;
