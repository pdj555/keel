import type { APIRoute } from "astro";
import { getCollection } from "astro:content";

export const GET: APIRoute = async ({ site }) => {
  const pages = (await getCollection("pages")).sort((a, b) => a.data.order - b.data.order);
  const links = pages.map((p) => `- [${p.data.title}](${new URL(`/docs/${p.id}.md`, site)}): ${p.data.about}`);
  return new Response(
    `# keel\n\n> A regression gate for LLM agents. It fails the build when one case breaks, even if the average holds.\n\n## Docs\n\n${links.join("\n")}\n- [Every page in one file](${new URL("llms-full.txt", site)})\n`,
  );
};
