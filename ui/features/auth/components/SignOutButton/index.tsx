"use client";
import { Alert,Button,Stack } from "@mui/material";
import { useLogout } from "../../queries/logout";
export function SignOutButton() {
 const logout=useLogout();
 return <Stack>{logout.error&&<Alert severity="error">Unable to confirm sign-out. Please retry.</Alert>}<Button disabled={logout.isPending} onClick={()=>logout.mutate()}>Sign out</Button></Stack>;
}
