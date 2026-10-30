/** Display cleanup only: keep the original API values intact for editing. */
export function collectionText(value: string | null | undefined): string {
  if (!value) return "";
  const entities: Record<string, string> = {
    amp: "&",
    quot: '"',
    apos: "'",
    lt: "<",
    gt: ">",
    nbsp: " ",
  };
  let text = value
    .replace(/&(#x[\da-f]+|#\d+|amp|quot|apos|lt|gt|nbsp);/gi, (entity, code: string) => {
      if (!code.startsWith("#")) return entities[code.toLowerCase()] ?? entity;
      const point =
        code[1].toLowerCase() === "x" ? parseInt(code.slice(2), 16) : parseInt(code.slice(1), 10);
      return point > 0 && point <= 0x10ffff && !(point >= 0xd800 && point <= 0xdfff)
        ? String.fromCodePoint(point)
        : entity;
    })
    .trim();
  // Some seed descriptions are wrapped in Markdown emphasis as well as a demo tag.
  const emphasis = /^(\*{1,3}|_{1,3})([\s\S]+)\1$/.exec(text);
  if (emphasis) text = emphasis[2].trim();
  return text.replace(/^(?:\[Demo\s*:[^\]\r\n]*\]\s*)+/i, "").trim();
}

/** Keep seeded account handles out of the presentation without changing ownership. */
export function collectionCreator(username: string): string {
  return username.startsWith("demo_launch-demo_") ? "Demo collection" : `@${username}`;
}
