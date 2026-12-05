"use client";
import { Alert, Button, Stack } from "@mui/material";
import { useProviderSignIn } from "../../queries/providers";
export function ProviderSignInButtons() {
  const signIn=useProviderSignIn();
  return <Stack spacing={1}>{signIn.error && <Alert severity="error">Unable to start provider sign-in. Please retry.</Alert>}
    <Button variant="outlined" disabled={signIn.isPending} onClick={()=>signIn.mutate("google")}>Continue with Google</Button>
    <Button variant="outlined" disabled={signIn.isPending} onClick={()=>signIn.mutate("github")}>Continue with GitHub</Button>
  </Stack>;
}
