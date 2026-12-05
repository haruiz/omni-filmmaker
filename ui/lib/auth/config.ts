import "server-only";
import { z } from "zod";

const origin = z.string().url().refine((value) => {
  const url = new URL(value);
  return url.origin === value && (url.protocol === "https:" ||
    (url.protocol === "http:" && ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname)));
}, "Use an exact HTTPS origin (HTTP only on localhost)");
const schema = z.object({
  NEXTAUTH_URL: origin,
  NEXTAUTH_SECRET: z.string().min(32),
  // The API service is reachable only over the private Compose network.
  INTERNAL_API_URL: z.union([origin, z.literal("http://api:8000")]),
  INTERNAL_API_SECRET: z.string().min(32),
  GOOGLE_CLIENT_ID: z.string().min(1),
  GOOGLE_CLIENT_SECRET: z.string().min(1),
  GITHUB_CLIENT_ID: z.string().min(1),
  GITHUB_CLIENT_SECRET: z.string().min(1),
});
/** Read server configuration lazily, without including secret values in errors. */
export function getAuthConfig(): z.infer<typeof schema> {
  const result = schema.safeParse(process.env);
  if (!result.success) {
    throw new Error(`Invalid server configuration: ${result.error.issues.map((issue) => issue.path.join(".")).join(", ")}`);
  }
  return result.data;
}
