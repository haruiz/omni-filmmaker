import { z } from "zod";
import { registerSchema } from "./schema";
export type RegisterValues = z.infer<typeof registerSchema>;
