import type { APIRoute } from "astro";
import { getCollection } from "astro:content";
import { markdown } from "../../markdown";

export async function getStaticPaths() {
  return (await getCollection("pages")).map((page) => ({ params: { page: page.id }, props: { page } }));
}

export const GET: APIRoute = ({ props }) => new Response(markdown(props.page));
