"use client";
import { useMutation,useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { logout } from "../services/logout";
export function useLogout() {
 const client=useQueryClient(),router=useRouter();
 return useMutation({mutationFn:logout,onSuccess:()=>{client.clear();router.replace("/login");router.refresh();}});
}
