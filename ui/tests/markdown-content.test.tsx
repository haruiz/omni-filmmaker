import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { MarkdownContent } from "@/components/MarkdownContent";

describe("screenplay Markdown", () => {
  it("renders headings, dialogue emphasis, lists, and GFM tables", () => {
    render(<MarkdownContent>{`# Scene 1

**NARRATOR:** *A quiet morning.*

- Open on the garden
- Fade out

| Shot | Duration |
| --- | --- |
| Wide | 9 seconds |`}</MarkdownContent>);
    expect(screen.getByRole("heading", { name: "Scene 1" })).toBeInTheDocument();
    expect(screen.getByText("NARRATOR:").tagName).toBe("STRONG");
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
    expect(screen.getByRole("table")).toBeInTheDocument();
  });

  it("does not render embedded HTML, remote images, or executable links", () => {
    const { container } = render(<MarkdownContent>{`<script>alert(1)</script>

![tracking](https://example.com/pixel.png)

[unsafe](javascript:alert%281%29)`}</MarkdownContent>);
    expect(container.querySelector("script, img")).toBeNull();
    expect(container.querySelector("a")?.getAttribute("href") ?? "").not.toContain("javascript:");
  });
});
