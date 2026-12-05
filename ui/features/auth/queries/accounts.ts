"use client";
import { useMutation } from "@tanstack/react-query";
import { forgotPassword, resetPassword, credentialSignIn, registerAccount, verifyEmail, resendVerification } from "../services/accounts";
export const authKeys = { all: ["auth"] as const };
export function useLoginMutation() { return useMutation({ mutationKey: [...authKeys.all, "login"], mutationFn: credentialSignIn }); }
export function useRegisterMutation() { return useMutation({ mutationKey: [...authKeys.all, "register"], mutationFn: registerAccount }); }
export function useVerifyEmailMutation() { return useMutation({ mutationKey: [...authKeys.all, "verify"], mutationFn: verifyEmail }); }
export function useResendMutation() { return useMutation({ mutationKey: [...authKeys.all, "resend"], mutationFn: resendVerification }); }

export function useForgotPasswordMutation() { return useMutation({mutationKey:[...authKeys.all,"forgot"],mutationFn:forgotPassword}); }
export function useResetPasswordMutation() { return useMutation({mutationKey:[...authKeys.all,"reset"],mutationFn:resetPassword}); }
