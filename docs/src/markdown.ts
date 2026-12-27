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
      ["What changed", "Baseline", "Now", "Build", "keel prints"],
      reference.rules.map((r) => [
        r.what, amount(r.before), amount(r.now), r.ok ? "passes" : "fails", r.says.map((line) => `\`${line}\``).join(", "),
      ]),
    ),
  Falls: () =>
    reference.falls
      .map(({ trials, most }) =>
        most.every((k) => k === null)
          ? `With ${trials} trials, nothing fails the build. Any fall could be luck.`
          : `With ${trials} trials:\n\n` +
            table(
              [`Baseline passes, of ${trials}`, "Build fails at this many or fewer"],
              most.map((k, before) => [before, k ?? "never"]).reverse(),
            ),
      )
      .join("\n\n"),
  Action: () =>
    table(["Input", "Default", "Meaning"], reference.action.map((i) => [`\`${i.name}\``, i.default, i.about])),
  ExitCodes: () => table(["Exit code", "Meaning"], reference.cli.exit_codes),
  CommandLine: () =>
    reference.cli.commands
      .map((c) =>
        [
          `## keel ${c.name}`,
          c.about,
          fence("bash", c.usage),
          c.examples.length > 0 && `Examples:\n\n${list(Object.fromEntries(c.examples))}`,
          c.options.length > 0 && `Options:\n\n${list(Object.fromEntries(c.options.map((o) => [o.flag, o.help])))}`,
        ]
          .filter(Boolean)
          .join("\n\n"),
      )
      .join("\n\n"),
  Python: () =>
    (reference.python as { title: string; about: string; entries: Entry[] }[])
      .map((s) => [`## ${s.title}`, s.about, ...s.entries.map((e) => entry(e))].filter(Boolean).join("\n\n"))
      .join("\n\n"),
};

export function markdown(page: { data: { title: string }; body?: string }): string {
  const body = (page.body ?? "")
    .replace(/^import .+\n/gm, "")
    .replace(/^\{\/\*.*\*\/\}\n\n?/gm, "")
    .replace(/^<(\w+) \/>$/gm, (_, name) => components[name]())
    .replace(/\]\(\/docs\/(\w+)/g, "](/docs/$1.md");
  return `# ${page.data.title}\n\n${body.trim()}\n`;
}
