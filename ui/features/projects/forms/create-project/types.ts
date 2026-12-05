import { z } from "zod";
import { createProjectSchema } from "./schema";
export type CreateProjectValues=z.infer<typeof createProjectSchema>;
