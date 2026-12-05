"use client";
import { useEffect,useState } from "react";
import { useSession } from "next-auth/react";
import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { validatedBrowserSession } from "./browser-session";
/** Revalidate ownerId on focus; retain its mounted workspace only while access is unresolved or valid. */
export function useSessionBoundary(ownerId:string):{verified:boolean;canRender:boolean} {
 const [verified,setVerified]=useState(false),client=useQueryClient(),router=useRouter();
 const [validatedOwner,setValidatedOwner]=useState<string|null>(null);
 const {status}=useSession();
 useEffect(()=>{
  let active=true,revision=0;
  const hide=()=>{document.documentElement.dataset.privateHidden="true";setVerified(false);};
  const check=async()=>{
   const current=++revision;hide();
   try {
    const session=await validatedBrowserSession();
    if(!active||current!==revision)return;
    if(session?.user?.id!==ownerId){setValidatedOwner(null);client.clear();router.replace(session?.user?"/projects":"/login");router.refresh();return;}
    delete document.documentElement.dataset.privateHidden;setValidatedOwner(ownerId);setVerified(true);
   } catch { /* Keep content concealed until a later successful validation. */ }
  };
  const leave=()=>{++revision;hide();client.clear();};
  const visibility=()=>{if(document.visibilityState==="visible")void check();};
  void check();window.addEventListener("pageshow",check);window.addEventListener("focus",check);window.addEventListener("pagehide",leave);document.addEventListener("visibilitychange",visibility);
  return()=>{active=false;window.removeEventListener("pageshow",check);window.removeEventListener("focus",check);window.removeEventListener("pagehide",leave);document.removeEventListener("visibilitychange",visibility);};
 },[ownerId,client,router,status]);
 return {verified:verified&&validatedOwner===ownerId&&status==="authenticated",canRender:validatedOwner===ownerId&&status!=="unauthenticated"};
}
