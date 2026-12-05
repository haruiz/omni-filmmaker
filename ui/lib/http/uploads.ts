import "server-only";
import { NextRequest } from "next/server";
import { backendRequest } from "./server";
import { backendToken } from "@/lib/auth/token";
import { validCsrf } from "@/lib/auth/csrf";

/** Authorize before reading multipart data, then proxy with bounded bytes and a shared deadline. */
export async function proxyUpload(request: NextRequest, id: string, edit = false): Promise<Response> {
  const headers={"Cache-Control":"private, no-store"};
  if (!(await validCsrf(request))) return Response.json({error:{code:"forbidden",message:"Refresh the form and retry."}},{status:403,headers});
  const token=await backendToken(request);
  if (!token) return Response.json({error:{code:"unauthorized",message:"Please sign in again."}},{status:401,headers});
  let bytes=0;
  try {
    const base = edit ? `/v1/projects/${encodeURIComponent(id)}` : `/v1/project-attempts/${encodeURIComponent(id)}`;
    const permission=await backendRequest(base,{},token);
    if (!permission.ok) return new Response(permission.body,{status:permission.status,headers});
    const bounded=request.body?.pipeThrough(new TransformStream<Uint8Array,Uint8Array>({ transform(chunk,controller) {
      bytes+=chunk.byteLength; if(bytes>22*1024*1024) throw new Error("UploadTooLarge"); controller.enqueue(chunk);
    }}));
    const init: RequestInit & {duplex:"half"}={method:edit ? "PATCH" : "PUT",headers:{"Content-Type":request.headers.get("content-type")??""},body:bounded,duplex:"half",signal:AbortSignal.timeout(600000)};
    const response=await backendRequest(edit ? base : `${base}/reference`,init,token);
    return new Response(response.body,{status:response.status,headers:{...headers,"Content-Type":"application/json",...(response.headers.has("Retry-After")?{"Retry-After":response.headers.get("Retry-After")!}:{})}});
  } catch {
    return Response.json({error:{code:bytes>22*1024*1024?"too_large":"upload_interrupted",message:bytes>22*1024*1024?"Image upload is too large.":"Upload interrupted. Retry with the same image."}},{status:bytes>22*1024*1024?413:503,headers});
  }
}
/** Proxy an authenticated original-image stream without Next's shared image optimizer. */
export async function proxyPreview(request: NextRequest,id: string):Promise<Response> {
  const token=await backendToken(request),headers={"Cache-Control":"private, no-store","X-Content-Type-Options":"nosniff"};
  if(!token)return new Response(null,{status:401,headers});
  try {
    const response=await backendRequest(`/v1/projects/${encodeURIComponent(id)}/reference`,{},token);
    return new Response(response.body,{status:response.status,headers:{...headers,"Content-Type":response.headers.get("Content-Type")??"application/octet-stream"}});
  } catch {return Response.json({error:{code:"image_unavailable",message:"Reference image is unavailable."}},{status:503,headers});}
}
