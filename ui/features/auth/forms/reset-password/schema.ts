import { z } from "zod";
export const schema = z.object({token:z.string().min(1,"This link is invalid or expired."),password:z.string().min(15,"Use 15–128 characters.").max(128,"Use 15–128 characters.")});
