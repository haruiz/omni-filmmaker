"use client";
import Link from "next/link";
import { Alert, Button, Stack, TextField, Typography } from "@mui/material";
import { useForgotPasswordForm } from "../../forms/forgot-password";
export function ForgotPasswordForm() {
 const {form,submit,pending,error,success}=useForgotPasswordForm();
 return <Stack component="form" onSubmit={submit} spacing={2} noValidate>
 <Typography variant="h4">Forgot your password?</Typography>
 {error && <Alert severity="error">{error}</Alert>}
 {success && <Alert severity="success">If eligible, check your email for the next step.</Alert>}
 
 <TextField label="Email" type="email" autoComplete="email" {...form.register("email")} error={Boolean(form.formState.errors.email)} helperText={form.formState.errors.email?.message}/>
 <Button type="submit" disabled={pending || success}>Send reset link</Button>
 <Link href="/login">Back to sign in</Link>
 </Stack>;
}
