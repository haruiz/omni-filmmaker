import { z } from "zod";

// Keep decimal text intact so validation never rounds the requested duration.
const duration = z.string().trim()
  .regex(/^\+?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/, "Enter a finite positive duration.")
  .refine(value => /[1-9]/.test(value.split(/[eE]/)[0]), "Duration must be greater than zero.");

const referenceImage = z.instanceof(File, { message: "Choose one reference image." })
  .refine(file => file.size > 0, "Choose a non-empty reference image.")
  .refine(file => file.size <= 20971520, "Choose an image up to 20 MiB.")
  .refine(file => ["image/jpeg", "image/png", "image/webp"].includes(file.type), "Choose a JPEG, PNG, or static WebP image.");

export const createProjectSchema = z.object({
  title: z.string().trim().min(1, "Enter a project title.").max(120, "Use at most 120 characters for the title."),
  description: z.string().trim().min(1, "Enter a description.").max(2000, "Use at most 2,000 characters for the description."),
  duration_seconds: duration,
  language: z.string().trim().min(1, "Specify the video language."),
  video_type: z.enum(["narrative", "dialogue", "mixed"], { error: "Select a video type." }),
  // The server independently checks image bytes, dimensions, and animation.
  image: referenceImage,
});
