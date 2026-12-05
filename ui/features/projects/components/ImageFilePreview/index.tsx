"use client";
import { useEffect, useRef } from "react";

/** Bind an original-file object URL to the image element and release it on replacement/unmount. */
export function ImageFilePreview({file,fallback,alt}:{file?:File;fallback?:string;alt:string}) {
  const image=useRef<HTMLImageElement>(null);
  useEffect(()=>{
    const url=file?URL.createObjectURL(file):fallback;
    if(image.current){if(url)image.current.src=url;else image.current.removeAttribute("src");}
    return ()=>{if(file&&url)URL.revokeObjectURL(url);};
  },[file,fallback]);
  // Original media intentionally bypasses shared Next.js image optimization.
  // eslint-disable-next-line @next/next/no-img-element
  return <img ref={image} alt={alt} style={{maxWidth:"100%",maxHeight:320,objectFit:"contain"}}/>;
}
