"use client";
import { Alert, Button, Paper, Stack, TextField, Typography, Link } from "@mui/material";
import { useRegisterForm } from "../../forms/register";
export function RegisterForm() {
  const { form, submit, pending, error, success } = useRegisterForm();
  return <Paper sx={{ p: 4, width: "100%", maxWidth: 460 }}><Stack component="form" onSubmit={submit} spacing={3} noValidate>
    <Typography variant="h4" component="h1">Create your account</Typography>
    <Typography>Use 15–128 characters for your password.</Typography>
    {error && <Alert severity="error">{error}</Alert>}
    {success && <Alert severity="success">If eligible, check your email for the next step.</Alert>}
    <TextField label="Email" type="email" {...form.register("email")} error={Boolean(form.formState.errors.email)} helperText={form.formState.errors.email?.message} fullWidth />
<TextField label="Password" type="password" {...form.register("password")} error={Boolean(form.formState.errors.password)} helperText={form.formState.errors.password?.message} fullWidth />
    <Button type="submit" variant="contained" disabled={pending}>{pending ? "Please wait…" : "Create your account"}</Button>
    <Link href="/login">Back to sign in</Link>
  </Stack></Paper>;
}
