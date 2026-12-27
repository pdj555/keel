// The copy buttons. This is the only script on the site.
const timers = new WeakMap<Element, number>();
let last = "";

document.addEventListener("click", async (event) => {
  const button = (event.target as Element).closest<HTMLButtonElement>(".copy button");
  if (!button) return;
  const status = button.nextElementSibling!;
  let said = await navigator.clipboard.writeText(button.value).then(() => "Copied", () => "Copy failed");
  // Screen readers skip a message that repeats the one before it.
  if (said === last) said += "\u00a0";
  last = said;
  status.textContent = said;
  clearTimeout(timers.get(button));
  timers.set(button, window.setTimeout(() => (status.textContent = ""), 1600));
});
