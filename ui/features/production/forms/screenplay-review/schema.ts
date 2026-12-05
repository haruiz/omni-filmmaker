import { z } from "zod";
export const reviewFormSchema = z.discriminatedUnion("decision", [
  z.object({ decision: z.literal("approve"), feedback: z.literal("").optional() }),
  z.object({ decision: z.literal("revise"), feedback: z.string().trim().min(1, "Describe the changes you want.").max(2000, "Use 2,000 characters or fewer.") }),
]);
export type { ReviewFormValues } from "./types";
