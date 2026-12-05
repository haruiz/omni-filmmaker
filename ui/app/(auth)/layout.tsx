import { Box } from "@mui/material";
export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return <Box component="main" sx={{ minHeight: "100vh", display: "grid", placeItems: "center", p: 3 }}>{children}</Box>;
}
