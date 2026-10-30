/** Repair spaced-out AI tables without joining ordinary paragraphs or fenced code. */
export function normalizeChatMarkdown(content: string): string {
  const lines = content.split("\n");
  const output: string[] = [];
  let fence = "";
  let table = false;
  const row = (line: string) => /^\s*\|.*\|\s*$/.test(line);
  const divider = (line: string) =>
    /^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$/.test(line);
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const marker = /^\s*(`{3,}|~{3,})/.exec(line)?.[1];
    if (marker) {
      if (!fence) fence = marker;
      else if (marker[0] === fence[0] && marker.length >= fence.length) fence = "";
      table = false;
      output.push(line);
      continue;
    }
    if (fence) {
      output.push(line);
      continue;
    }
    if (!line.trim()) {
      let next = i + 1;
      while (next < lines.length && !lines[next].trim()) next++;
      if (
        (table && row(lines[next] ?? "")) ||
        (row(output.at(-1) ?? "") && divider(lines[next] ?? ""))
      )
        continue;
    }
    if (divider(line) && row(output.at(-1) ?? "")) table = true;
    else if (!row(line)) table = false;
    // The assistant sometimes mixes both Markdown ordered-list delimiters.
    output.push(line.replace(/^(\s*\d+)\)\s+/, "$1. "));
  }
  return output.join("\n");
}

type MarkdownNode = { type: string; value?: string; url?: string; children?: MarkdownNode[] };

/** Keep CineBox title references clickable, without modifying code blocks or links. */
export function remarkTitleReferences() {
  return (tree: MarkdownNode) => {
    function visit(node: MarkdownNode) {
      if (!node.children || ["link", "linkReference", "code"].includes(node.type)) return;
      node.children = node.children.flatMap((child) => {
        if (
          child.type === "text" ||
          (child.type === "inlineCode" && /^(movie|tv):\d+$/.test(child.value ?? ""))
        ) {
          const text = child.value ?? "";
          const nodes: MarkdownNode[] = [];
          let start = 0;
          for (const match of text.matchAll(/\b(movie|tv):(\d+)\b/g)) {
            if (!Number.isSafeInteger(Number(match[2])) || Number(match[2]) <= 0) continue;
            if (match.index > start)
              nodes.push({ type: "text", value: text.slice(start, match.index) });
            nodes.push({
              type: "link",
              url: `/media/${match[1]}/${match[2]}`,
              children: [{ type: "text", value: "View title" }],
            });
            start = match.index + match[0].length;
          }
          if (!nodes.length) return [child];
          if (start < text.length) nodes.push({ type: "text", value: text.slice(start) });
          return nodes;
        }
        visit(child);
        return [child];
      });
    }
    visit(tree);
  };
}
