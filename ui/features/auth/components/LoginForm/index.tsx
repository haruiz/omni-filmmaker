"use client";
import { Alert, Button, Paper, Stack, TextField, Typography, Link } from "@mui/material";
import { ProviderSignInButtons } from "../ProviderSignInButtons";
import { useLoginForm } from "../../forms/login";
const signInErrors: Record<string,string> = {
  OAuthCallback: "Google or GitHub could not complete the callback. Start sign-in again from localhost:3000. If it repeats, check the frontend authentication log.",
  Callback: "The app could not finish creating your session. Check that the backend on port 8000 is running, then try again.",
  OAuthAccountNotLinked: "Use the sign-in method originally used for this account.",
  Configuration: "The sign-in server is not configured correctly. Check the frontend authentication log.",
};
/** Show a known failure category without exposing arbitrary provider error text. */
export function LoginForm({ providerError }: { providerError?: string }) {
  const { form, submit, pending, error, success } = useLoginForm();
  return <Paper sx={{ p: 4, width: "100%", maxWidth: 460 }}><Stack component="form" onSubmit={submit} spacing={3} noValidate>
    <Typography variant="h4" component="h1">Sign in</Typography>
    
    {providerError && <Alert severity="error">{signInErrors[providerError] ?? "Sign-in could not be completed. Check the frontend authentication log and try again."}</Alert>}
    {error && <Alert severity="error">{error}</Alert>}
    {success && <Alert severity="success">If eligible, check your email for the next step.</Alert>}
    <TextField label="Email" type="email" {...form.register("email")} error={Boolean(form.formState.errors.email)} helperText={form.formState.errors.email?.message} fullWidth />
<TextField label="Password" type="password" {...form.register("password")} error={Boolean(form.formState.errors.password)} helperText={form.formState.errors.password?.message} fullWidth />
    <Button type="submit" variant="contained" disabled={pending}>{pending ? "Please wait…" : "Sign in"}</Button>
    <Link href="/forgot-password">Forgot your password?</Link>
    <ProviderSignInButtons />
    <Link href="/register">Create an account</Link><Link href="/verify-email">Verify your email</Link>
  </Stack></Paper>;
}
