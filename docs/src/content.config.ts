import { defineCollection } from "astro:content";
import { glob } from "astro/loaders";
import { z } from "astro/zod";

const pages = defineCollection({
  loader: glob({ base: "./src/content", pattern: "*.mdx" }),
  schema: z.object({
    title: z.string(),
    nav: z.string(),
    about: z.string(),
    order: z.number(),
  }),
});

export const collections = { pages };
