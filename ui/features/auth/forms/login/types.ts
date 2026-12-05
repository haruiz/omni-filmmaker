import { z } from "zod";
import { loginSchema } from "./schema";
export type LoginValues = z.infer<typeof loginSchema>;
