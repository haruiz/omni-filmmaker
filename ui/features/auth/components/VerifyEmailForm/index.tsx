"use client";
import { Alert, Button, Paper, Stack, TextField, Typography, Link } from "@mui/material";
import { useVerifyEmailForm } from "../../forms/verify-email";
export function VerifyEmailForm({ token = "" }: { token?: string }) {
  const { form, submit, pending, error, success } = useVerifyEmailForm({ token });
  return <Paper sx={{ p: 4, width: "100%", maxWidth: 460 }}><Stack component="form" onSubmit={submit} spacing={3} noValidate>
    <Typography variant="h4" component="h1">Verify your email</Typography>
    
    {error && <Alert severity="error">{error}</Alert>}
    {success && <Alert severity="success">Your email is verified. You can sign in.</Alert>}
    <TextField label="Token" type="text" {...form.register("token")} error={Boolean(form.formState.errors.token)} helperText={form.formState.errors.token?.message} fullWidth />
    <Button type="submit" variant="contained" disabled={pending}>{pending ? "Please wait…" : "Verify your email"}</Button>
    <Link href="/login">Back to sign in</Link>
  </Stack></Paper>;
}
