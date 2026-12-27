// Each page as plain Markdown, for people and agents that would rather read that.
import reference from "./reference.json";

type About = Record<string, string>;
type Entry = {
  name: string; signature: string; text: string[];
  about?: About; raises?: About; returns?: string; example?: string; members?: Entry[];
};

const table = (head: string[], rows: (string | number)[][]) =>
  [head, head.map(() => "---"), ...rows].map((row) => `| ${row.join(" | ")} |`).join("\n");
const fence = (language: string, code: string) => "```" + `${language}\n${code}\n` + "```";
const list = (items: About = {}) => Object.entries(items).map(([k, v]) => `- \`${k}\`: ${v}`).join("\n");
const amount = (v: number | string | null) => (v === null ? "crash" : typeof v === "string" ? "none" : v.toFixed(2));

function entry(e: Entry, level = "###"): string {
  const parts = [`${level} ${e.name}`, fence("python", e.signature), ...e.text, list(e.about)];
  if (e.returns) parts.push(`Returns: ${e.returns}`);
  if (e.raises) parts.push(`Raises:\n\n${list(e.raises)}`);
  if (e.example) parts.push(fence("python", e.example));
  return [...parts, ...(e.members ?? []).map((m) => entry(m, "####"))].filter(Boolean).join("\n\n");
}

const components: Record<string, () => string> = {
  Rules: () =>
    table(
      ["What changed", "Baseline", "Now", "Build"],
      reference.rules.map((r) => [r.what, amount(r.before), amount(r.now), r.ok ? "passes" : "fails"]),
    ),
  Grid: () =>
    table(
      ["Baseline passes, of 10", "Build fails at this many or fewer"],
      reference.grid
        .map((cells, before) => [before, cells.includes(true) ? cells.lastIndexOf(true) || "0" : "never"])
        .reverse(),
    ),
  Least: () =>
    table(
      ["Trials", "A case that always passed fails the build at"],
      reference.least.map((r) => [r.trials, r.caught === null ? "never" : `${r.caught} of ${r.trials} or fewer`]),
    ),
  Action: () =>
    table(["Input", "Default", "Meaning"], reference.action.map((i) => [`\`${i.name}\``, i.default, i.about])),
  ExitCodes: () => table(["Exit code", "Meaning"], reference.cli.exit_codes),
  CommandLine: () =>
    reference.cli.commands
      .map((c) =>
        [`## keel ${c.name}`, c.about, fence("bash", c.usage), ...c.options.map((o) => `- \`${o.flag}\`: ${o.help}`)]
          .join("\n\n")
          .replace(/\n\n- /g, "\n- ")
          .replace("```\n- ", "```\n\n- "),
      )
      .join("\n\n"),
  Python: () =>
    (reference.python as { title: string; entries: Entry[] }[])
      .map((s) => [`## ${s.title}`, ...s.entries.map((e) => entry(e))].join("\n\n"))
      .join("\n\n"),
};

export function markdown(page: { data: { title: string }; body?: string }): string {
  const body = (page.body ?? "")
    .replace(/^import .+\n/gm, "")
    .replace(/^\{\/\*.*\*\/\}\n\n?/gm, "")
    .replace(/^<(\w+) \/>$/gm, (_, name) => components[name]())
    .replace(/\]\(\/(\w+)/g, "](/$1.md");
  return `# ${page.data.title}\n\n${body.trim()}\n`;
}
