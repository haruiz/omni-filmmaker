"use client";
import { useMutation } from "@tanstack/react-query";
import { providerSignIn } from "../services/provider-signin";
export function useProviderSignIn() { return useMutation({ mutationFn:providerSignIn }); }
