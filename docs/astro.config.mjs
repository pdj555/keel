import mdx from "@astrojs/mdx";
import { defineConfig } from "astro/config";

// Names a code block after its file, and tells commands from their output.
const blocks = {
  pre(node) {
    const title = /title="([^"]+)"/.exec(this.options.meta?.__raw ?? "")?.[1];
    if (title) node.properties["data-title"] = title;
  },
  line(node, number) {
    if (this.options.lang !== "console") return;
    const text = this.source.split("\n")[number - 1];
    if (!text.startsWith("$ ")) this.addClassToHast(node, text.startsWith("FAIL") ? "out fail" : "out");
  },
};

export default defineConfig({
  site: "https://keel.pdj.dev",
  trailingSlash: "never",
  build: { format: "file" },
  integrations: [mdx()],
  markdown: {
    shikiConfig: { theme: "css-variables", transformers: [blocks] },
  },
});
