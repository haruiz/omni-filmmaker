import type { z } from "zod";
import { schema } from "./schema";
export type Values = z.infer<typeof schema>;
