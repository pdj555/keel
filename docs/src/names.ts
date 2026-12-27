// Where each name on the Python page lives, so text can link to it.
import reference from "./reference.json";

const places = new Map<string, string>([["keel.providers", "providers"]]);
for (const { entries } of reference.python as { entries: { name: string; id: string; members?: { name: string }[] }[] }[]) {
  for (const { name, id, members = [] } of entries) {
    places.set(name, id);
    for (const member of members) places.set(`${name}.${member.name}`, `${id}-${member.name}`);
  }
}

/** The link for a name, or undefined. `within` is the class being described, whose methods go by their short names. */
export function link(name: string, within = ""): string | undefined {
  const id = name === within ? undefined : (places.get(name) ?? places.get(`${within}.${name}`));
  return id && `/docs/python#${id}`;
}
