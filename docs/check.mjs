// After a build: every internal link and anchor resolves, ids are unique, and the text
// versions hold no leftover markup. Run with `pnpm check`.
import { readdirSync, readFileSync } from "node:fs";

const dist = new URL("./dist/", import.meta.url);
const files = readdirSync(dist);
const pages = Object.fromEntries(
  files.filter((f) => f.endsWith(".html")).map((f) => [f === "index.html" ? "/" : `/${f.slice(0, -5)}`, readFileSync(new URL(f, dist), "utf8")]),
);
const ids = Object.fromEntries(Object.entries(pages).map(([path, html]) => [path, [...html.matchAll(/ id="([^"]+)"/g)].map((m) => m[1])]));
const problems = [];

for (const [path, html] of Object.entries(pages)) {
  const repeated = ids[path].filter((id, i) => ids[path].indexOf(id) !== i);
  if (repeated.length) problems.push(`${path}: repeated ids ${[...new Set(repeated)]}`);
  for (const [, href] of html.matchAll(/<a [^>]*href="([^"]+)"/g)) {
    if (/^https?:/.test(href)) continue;
    const [to, id] = href.split("#");
    const target = to || path;
    if (files.includes(target.slice(1))) continue;
    if (!pages[target]) problems.push(`${path}: no page for ${href}`);
    else if (id && !ids[target].includes(id)) problems.push(`${path}: no anchor for ${href}`);
  }
}
for (const file of files.filter((f) => /\.(md|txt)$/.test(f))) {
  const prose = readFileSync(new URL(file, dist), "utf8").replace(/```[\s\S]*?```/g, "").replace(/`[^`\n]*`/g, "");
  if (/<[A-Z]|^import |\{\/\*|undefined|\[object/m.test(prose)) problems.push(`${file}: leftover markup`);
}
if (problems.length) {
  console.error(problems.join("\n"));
  process.exit(1);
}
console.log(`${Object.keys(pages).length} pages, every link resolves`);
