import type { Production } from "@/features/production/models/production";
export type VideoType="narrative"|"dialogue"|"mixed";
export type MovieProject={revision:string;production?:Production;id:string;title:string;description:string;duration_seconds:string;language:string;video_type:VideoType;status:"draft";output_uri:string;created_at:string;reference_image:{id:string;filename:string;content_type:string;size_bytes:number;preview_path:string}};
export type CreationAttempt={attempt_id:string;project_id:string;state:string;expires_at:string;upload_path:string;project:MovieProject|null};
export type ProjectPage={items:MovieProject[];next_cursor:string|null};
export const videoTypes={narrative:"Narrator-led story only",dialogue:"Character conversation only",mixed:"Both narration and character dialogue"};
