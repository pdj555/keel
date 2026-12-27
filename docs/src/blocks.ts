// Code blocks. Names a block after its file, tells commands from their output,
// and adds a copy button that takes the commands and leaves the output.
import type { ShikiTransformer } from "shiki";

const COMMAND = "$ ";

export const blocks: ShikiTransformer = {
  pre(node) {
    const title = /title="([^"]+)"/.exec(this.options.meta?.__raw ?? "")?.[1];
    if (title) node.properties["data-title"] = title;
  },
  line(node, number) {
    if (this.options.lang !== "console") return;
    const text = this.source.split("\n")[number - 1];
    if (!text.startsWith(COMMAND)) this.addClassToHast(node, text.startsWith("FAIL") ? "out fail" : "out");
  },
  root(root) {
    const { lang } = this.options;
    const lines = this.source.trimEnd().split("\n");
    const commands = lines.filter((line) => line.startsWith(COMMAND)).map((line) => line.slice(COMMAND.length));
    const value = (lang === "console" ? commands : lines).join("\n");
    const title = /title="([^"]+)"/.exec(this.options.meta?.__raw ?? "")?.[1];
    const what = title ?? (lang === "console" || lang === "bash" ? "command" : "code");
    const element = (tagName: string, properties: Record<string, string>, children: any[]) =>
      ({ type: "element", tagName, properties, children }) as const;
    root.children = [
      element("div", { class: "code" }, [
        ...root.children,
        element("div", { class: "copy" }, [
          element("button", { type: "button", value, "aria-label": `Copy ${what}` }, [{ type: "text", value: "Copy" }]),
          element("span", { role: "status" }, []),
        ]),
      ]),
    ];
  },
};
