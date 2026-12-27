import type { APIRoute } from "astro";
import { getCollection } from "astro:content";
import { markdown } from "../markdown";

export const GET: APIRoute = async () => {
  const pages = (await getCollection("pages")).sort((a, b) => a.data.order - b.data.order);
  return new Response(pages.map(markdown).join("\n---\n\n"));
};
