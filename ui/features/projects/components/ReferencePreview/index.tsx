"use client";
import { useState } from "react";
import { Alert,Button } from "@mui/material";
export function ReferencePreview({path}:{path:string}) {
 const [unavailable,setUnavailable]=useState(false);
 if(unavailable)return <Alert severity="warning">Reference image is unavailable.<Button onClick={()=>setUnavailable(false)}>Retry preview</Button></Alert>;
 // Authenticated original media must bypass shared image optimization.
 // eslint-disable-next-line @next/next/no-img-element
 return <img src={path} alt="Project reference" onError={()=>setUnavailable(true)} style={{maxWidth:"100%",maxHeight:600,objectFit:"contain"}}/>;
}
