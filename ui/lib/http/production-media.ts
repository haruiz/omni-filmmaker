import "server-only";
import { NextRequest } from "next/server";
import { backendToken } from "@/lib/auth/token";
import { backendRequest } from "./server";

/** Relay bounded media streams and cancel upstream on disconnect or an idle deadline. */
export async function proxyProductionMedia(request: NextRequest, path: string): Promise<Response> {
  const controller = new AbortController();
  const abort = () => controller.abort();
  request.signal.addEventListener("abort", abort, { once: true });
  const headerTimer = setTimeout(abort, 15000);
  let reader: ReadableStreamDefaultReader<Uint8Array> | undefined;
  const cleanup = () => { clearTimeout(headerTimer); request.signal.removeEventListener("abort", abort); };
  try {
    const token = await backendToken(request);
    if (!token) { cleanup(); return new Response(null, { status: 401 }); }
    const headers = new Headers();
    for (const name of ["Range", "If-Range"]) {
      const value = request.headers.get(name); if (value) headers.set(name, value);
    }
    const upstream = await backendRequest(path, { method: request.method, headers, signal: controller.signal }, token);
    clearTimeout(headerTimer);
    const responseHeaders = new Headers({ "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff" });
    for (const name of ["Content-Type", "Content-Length", "Content-Range", "Accept-Ranges", "ETag"]) {
      const value = upstream.headers.get(name); if (value) responseHeaders.set(name, value);
    }
    if (request.method === "HEAD" || !upstream.body) {
      await upstream.body?.cancel(); cleanup(); return new Response(null, { status: upstream.status, headers: responseHeaders });
    }
    reader = upstream.body.getReader();
    const stream = new ReadableStream<Uint8Array>({
      async pull(destination) {
        const timer = setTimeout(abort, 30000);
        try {
          const part = await reader!.read();
          if (part.done) { cleanup(); destination.close(); }
          else destination.enqueue(part.value);
        } catch (error) { cleanup(); controller.abort(); destination.error(error); }
        finally { clearTimeout(timer); }
      },
      async cancel() { controller.abort(); cleanup(); await reader?.cancel(); },
    });
    return new Response(stream, { status: upstream.status, headers: responseHeaders });
  } catch {
    controller.abort(); cleanup(); await reader?.cancel().catch(() => undefined);
    return new Response(null, { status: 503, headers: { "Cache-Control": "private, no-store" } });
  }
}
