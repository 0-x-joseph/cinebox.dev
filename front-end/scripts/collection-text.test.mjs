import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import ts from "typescript";
const source = await readFile(new URL("../lib/collection-text.ts", import.meta.url), "utf8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2020 },
});
const { collectionText, collectionCreator } = await import(
  `data:text/javascript;base64,${Buffer.from(outputText).toString("base64")}`
);
assert.equal(
  collectionText("*[Demo: launch-demo] Stories I keep coming back to.&#x20;*"),
  "Stories I keep coming back to.",
);
assert.equal(collectionText("[Demo: launch-demo] Crime &amp; cinema"), "Crime & cinema");
assert.equal(
  collectionText("A critic’s favorites — 1970–1999."),
  "A critic’s favorites — 1970–1999.",
);
assert.equal(
  collectionText("R&amp;B &#39;classics&#39; &quot;collection&quot;"),
  `R&B 'classics' "collection"`,
);
assert.equal(collectionText("&#x1F3AC; &#x110000;"), "🎬 &#x110000;");
assert.equal(collectionText(null), "");
assert.equal(collectionText("[Demo: launch-demo]"), "");
assert.equal(collectionText("&lt;script&gt;example&lt;/script&gt;"), "<script>example</script>");
console.log(
  "PASS: demo labels, encoded text, emphasis, missing descriptions, preserved endpoint content",
);

assert.equal(collectionCreator("demo_launch-demo_noah2"), "Demo collection");
assert.equal(collectionCreator("noah"), "@noah");
