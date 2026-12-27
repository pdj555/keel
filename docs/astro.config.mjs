import mdx from "@astrojs/mdx";
import { defineConfig } from "astro/config";
import { blocks } from "./src/blocks.ts";

export default defineConfig({
  site: "https://keel.pdj.dev",
  trailingSlash: "never",
  build: { format: "file" },
  integrations: [mdx()],
  markdown: {
    shikiConfig: { theme: "css-variables", transformers: [blocks] },
  },
});
