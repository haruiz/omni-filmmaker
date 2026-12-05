"use client";
import { Alert, Button, Stack, TextField, Typography } from "@mui/material";
import { useResendVerificationForm } from "../../forms/resend-verification";
export function ResendVerificationForm() {
  const { form, submit, pending, error, success } = useResendVerificationForm();
  return <Stack component="form" onSubmit={submit} spacing={2} noValidate>
    <Typography variant="h6">Need another verification link?</Typography>
    {error && <Alert severity="error">{error}</Alert>}
    {success && <Alert severity="success">If eligible, check your email for the next step.</Alert>}
    <TextField label="Email" type="email" {...form.register("email")} error={Boolean(form.formState.errors.email)} helperText={form.formState.errors.email?.message} />
    <Button type="submit" disabled={pending}>Send verification link</Button>
  </Stack>;
}
