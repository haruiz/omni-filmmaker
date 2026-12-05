import { z } from "zod";
export const resendSchema = z.object({ email: z.string().trim().email("Enter a valid email address.") });
