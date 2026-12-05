import type { CreateProjectValues } from "./types";
/** Preserve explicit values; transfer the File separately from JSON metadata. */
export function toPayload(values:CreateProjectValues) {return {title:values.title,description:values.description,duration_seconds:values.duration_seconds,language:values.language,video_type:values.video_type};}
