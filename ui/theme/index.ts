"use client";
import { createTheme } from "@mui/material/styles";

const surface = { canvas: "#0d1013", panel: "#161b21", raised: "#1d242c", line: "#2a333d" };

export const theme = createTheme({
  palette: {
    mode: "dark", primary: { main: "#4fb3a0", contrastText: "#06100e" },
    secondary: { main: "#7aa2f7" },
    background: { default: surface.canvas, paper: surface.panel },
    text: { primary: "#e7edf3", secondary: "#93a1ad" }, divider: surface.line,
    error: { main: "#f2686c" }, warning: { main: "#e0a458" }, success: { main: "#5cc98c" },
    action: { hover: "rgba(255,255,255,0.06)", selected: "rgba(79,179,160,0.16)" },
  },
  typography: {
    fontFamily: "var(--font-geist-sans), Arial, sans-serif",
    h4: { fontWeight: 700, letterSpacing: "-0.035em", fontSize: "2rem" },
    h6: { fontWeight: 650, letterSpacing: "-0.02em" },
    button: { textTransform: "none", fontWeight: 600 },
    overline: { letterSpacing: ".12em", fontWeight: 650 },
  },
  shape: { borderRadius: 12 },
  components: {
    MuiButton: { defaultProps: { disableElevation: true }, styleOverrides: { root: { minHeight: 42, paddingInline: 18 } } },
    MuiPaper: {
      defaultProps: { elevation: 0 },
      styleOverrides: { root: { backgroundImage: "none", border: `1px solid ${surface.line}` } },
    },
    MuiOutlinedInput: { styleOverrides: { root: { backgroundColor: surface.raised } } },
    MuiChip: { styleOverrides: { root: { fontWeight: 600 } } },
    MuiTooltip: { defaultProps: { arrow: true } },
  },
});

/** Editor chrome tokens shared by the timeline surfaces. */
export const editorSurface = surface;
