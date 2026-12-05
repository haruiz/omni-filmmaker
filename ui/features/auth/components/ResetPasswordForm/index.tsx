"use client";
import Link from "next/link";
import { Alert, Button, Stack, TextField, Typography } from "@mui/material";
import { useResetPasswordForm } from "../../forms/reset-password";
export function ResetPasswordForm({token}:{token:string}) {
 const {form,submit,pending,error,success}=useResetPasswordForm(token);
 return <Stack component="form" onSubmit={submit} spacing={2} noValidate>
 <Typography variant="h4">Reset your password</Typography>
 {error && <Alert severity="error">{error}</Alert>}
 {success && <Alert severity="success">Your password has been reset. Sign in with your new password.</Alert>}
 {form.formState.errors.token && <Alert severity="error">{form.formState.errors.token.message}</Alert>}
 <TextField label="New password" type="password" autoComplete="new-password" {...form.register("password")} error={Boolean(form.formState.errors.password)} helperText={form.formState.errors.password?.message}/>
 <Button type="submit" disabled={pending || success}>Reset password</Button>
 <Link href="/login">Back to sign in</Link>
 </Stack>;
}
