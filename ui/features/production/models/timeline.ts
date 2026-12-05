import { z } from "zod";
const decimal = z.string().regex(/^\d+(\.\d+)?$/).refine(value => Number.isFinite(Number(value)));
const mediaPath = z.string().regex(/^\/api\/projects\/[a-f0-9-]+\/productions\/[a-f0-9-]+\/assets\/[a-f0-9-]+$/);
/** Authored storyboard fields, recorded when the chunk was planned. */
export const chunkScriptSchema = z.object({
  characters: z.array(z.string()).default([]),
  scene_description: z.string().nullable().default(null),
  script: z.string().nullable().default(null),
  opening_continuity: z.string().nullable().default(null),
  completed_action: z.string().nullable().default(null),
  starting_state: z.string().nullable().default(null),
  continuation_action: z.string().nullable().default(null),
  forbidden_repetition: z.string().nullable().default(null),
  ending_continuity: z.string().nullable().default(null),
  transition_to_next: z.string().nullable().default(null),
  story_mode: z.string().nullable().default(null),
  language: z.string().nullable().default(null),
});
export const timelineSchema = z.object({
  project_id: z.uuid(), attempt_id: z.uuid(), duration_text: decimal, movie_url: mediaPath.nullable(),
  chunks: z.array(z.object({ id: z.uuid(), sequence: z.number().int().positive(), duration_text: decimal,
    start_text: decimal, end_text: decimal, url: mediaPath,
    script: chunkScriptSchema.nullable().default(null),
    status: z.enum(["planned", "generating", "saving", "ready", "failed"]).default("ready"),
    error: z.string().nullable().default(null) })).min(1),
});
export type Timeline = z.infer<typeof timelineSchema>;
export type TimelineChunk = Timeline["chunks"][number];
export type ChunkScript = z.infer<typeof chunkScriptSchema>;
