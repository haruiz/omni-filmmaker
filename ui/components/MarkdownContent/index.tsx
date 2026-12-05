import { Box } from "@mui/material";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

/** Render screenplay Markdown with readable typography and without embedded HTML. */
export function MarkdownContent({ children }: { children: string }) {
  return (
    <Box sx={{
      my: 2, mb: 3, lineHeight: 1.75, overflowWrap: "anywhere",
      "& h1, & h2, & h3, & h4, & h5, & h6": { lineHeight: 1.3, mt: 3, mb: 1, fontWeight: 600 },
      "& h1": { fontSize: "1.65rem" }, "& h2": { fontSize: "1.35rem" },
      "& h3, & h4, & h5, & h6": { fontSize: "1.1rem" },
      "& > :first-child": { mt: 0 }, "& p": { my: 1.5, whiteSpace: "pre-line" },
      "& ul, & ol": { pl: 3 }, "& li": { mb: 0.5 },
      "& blockquote": { mx: 0, pl: 2, borderLeft: 3, borderColor: "divider", color: "text.secondary" },
      "& a": { color: "primary.main", textUnderlineOffset: "3px" },
      "& pre": { overflowX: "auto", p: 2, bgcolor: "action.hover", borderRadius: 1 },
      "& code": { fontSize: "0.9em", bgcolor: "action.hover", borderRadius: 0.5 },
      "& table": { display: "block", overflowX: "auto", borderCollapse: "collapse", my: 2 },
      "& th, & td": { border: 1, borderColor: "divider", px: 1.5, py: 1, textAlign: "left" },
      "& th": { bgcolor: "action.hover" }, "& hr": { border: 0, borderTop: 1, borderColor: "divider", my: 3 },
    }}>
      <ReactMarkdown remarkPlugins={[remarkGfm]} skipHtml disallowedElements={["img"]}>
        {children}
      </ReactMarkdown>
    </Box>
  );
}
