import { describe, it, expect } from "vitest";
import { transform } from "../../src/ast_engine/transformer.js";

describe("Select dropdown conversion (pass 3b)", () => {
  it("converts selectByValue to selectOption({ value })", () => {
    const { code, stats, unconvertedPatterns } = transform("await new Select(elem).selectByValue('opt1');\n");
    expect(code).toContain("elem.selectOption({ value: 'opt1' })");
    expect(stats.actionsConverted).toBe(1);
    expect(unconvertedPatterns).toHaveLength(0);
  });

  it("converts selectByVisibleText to selectOption({ label })", () => {
    const { code } = transform("await new Select(elem).selectByVisibleText('Option A');\n");
    expect(code).toContain("elem.selectOption({ label: 'Option A' })");
  });

  it("converts selectByIndex to selectOption({ index })", () => {
    const { code } = transform("await new Select(elem).selectByIndex(2);\n");
    expect(code).toContain("elem.selectOption({ index: 2 })");
  });

  it("converts deselectAll to selectOption([])", () => {
    const { code } = transform("await new Select(elem).deselectAll();\n");
    expect(code).toContain("elem.selectOption([])");
  });

  it("does not convert selectByValue when the receiver isn't a genuine new Select(...)", () => {
    // Two-statement binding — Python's own equally-scoped limitation, not tracked here either.
    const { code, unconvertedPatterns } = transform(
      "const select = new Select(elem);\nawait select.selectByValue('opt1');\n"
    );
    expect(code).toContain("select.selectByValue('opt1')");
    expect(unconvertedPatterns).toContainEqual(expect.objectContaining({ patternType: "select_operation" }));
  });

  it("flags deselectByValue as select_operation (no incremental-deselect equivalent)", () => {
    const { code, unconvertedPatterns } = transform("await new Select(elem).deselectByValue('opt1');\n");
    expect(code).toContain("deselectByValue");
    expect(unconvertedPatterns).toContainEqual(expect.objectContaining({ patternType: "select_operation" }));
  });

  it("flags getOptions() on a genuine Select receiver as select_query", () => {
    const { unconvertedPatterns } = transform("const opts = await new Select(elem).getOptions();\n");
    expect(unconvertedPatterns).toContainEqual(expect.objectContaining({ patternType: "select_query" }));
  });

  it("flags getAllSelectedOptions()/getFirstSelectedOption() as select_query", () => {
    const { unconvertedPatterns: p1 } = transform("await new Select(elem).getAllSelectedOptions();\n");
    expect(p1).toContainEqual(expect.objectContaining({ patternType: "select_query" }));
    const { unconvertedPatterns: p2 } = transform("await new Select(elem).getFirstSelectedOption();\n");
    expect(p2).toContainEqual(expect.objectContaining({ patternType: "select_query" }));
  });

  it("does not flag getOptions() on an unrelated (non-Select) receiver", () => {
    const { unconvertedPatterns } = transform("const opts = await someOtherThing.getOptions();\n");
    expect(unconvertedPatterns.filter((p) => p.patternType === "select_query")).toHaveLength(0);
  });
});
