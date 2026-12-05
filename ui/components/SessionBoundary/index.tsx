"use client";
import { Typography } from "@mui/material";
import { useSessionBoundary } from "@/lib/auth/use-session-boundary";
/** Conceal children during session checks without discarding the validated owner's form state. */
export function SessionBoundary({ownerId,children}:{ownerId:string;children:React.ReactNode}):React.JSX.Element {
 const {verified,canRender}=useSessionBoundary(ownerId);
 return <>
  {!verified&&<Typography role="status">Checking your session…</Typography>}
  {canRender&&<div data-private-workspace key={ownerId} hidden={!verified}>{children}</div>}
 </>;
}
