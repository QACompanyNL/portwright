import { describe, it, expect } from "vitest";
import { transform } from "../../src/ast_engine/transformer.js";

describe("untouched-code fidelity", () => {
  it("leaves formatting, comments, and TS types on unrelated lines exactly as written", () => {
    const source =
      "// leading comment\n" +
      "function helper(x: number): number {\n" +
      "  return x + 1; // trailing comment\n" +
      "}\n" +
      "\n" +
      "async function run() {\n" +
      "  const y = helper(2);\n" +
      "  console.log(y);\n" +
      "}\n";

    const { code } = transform(source);
    expect(code).toBe(source);
  });

  it("only rewrites the targeted line, leaving sibling lines byte-for-byte intact", () => {
    const source =
      "async function run() {\n" +
      "  const   x =   1;  // odd spacing, untouched\n" +
      "  await elem.click();\n" +
      "}\n";

    const { code } = transform(source);
    const lines = code.split("\n");
    expect(lines[1]).toBe("  const   x =   1;  // odd spacing, untouched");
  });

  it("preserves an untouched sibling string literal's own quote style", () => {
    const source = "const label = \"has'apostrophe\";\nconst el = await driver.findElement(By.id('username'));\n";
    const { code } = transform(source);
    expect(code).toContain("const label = \"has'apostrophe\";");
    expect(code).toContain("driver.locator('#username')");
  });
});
