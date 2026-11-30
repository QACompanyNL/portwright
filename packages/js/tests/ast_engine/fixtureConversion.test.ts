import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { transform } from "../../src/ast_engine/transformer.js";

const FIXTURES_DIR = join(dirname(fileURLToPath(import.meta.url)), "..", "fixtures");

describe("multi_pattern fixture", () => {
  const input = readFileSync(join(FIXTURES_DIR, "multi_pattern.ts"), "utf-8");
  const expected = readFileSync(join(FIXTURES_DIR, "multi_pattern_expected.ts"), "utf-8");

  it("converts the full input file to the expected output byte-for-byte", () => {
    const { code } = transform(input);
    expect(code).toBe(expected);
  });

  it("reports the expected conversion and TODO counts", () => {
    const { stats, unconvertedPatterns } = transform(input);
    expect(stats).toEqual({
      importsConverted: 2,
      locatorsConverted: 2,
      actionsConverted: 5,
      cleanupsApplied: 1,
      fixturesConverted: 0,
    });
    expect(unconvertedPatterns.map((p) => p.patternType)).toEqual(["switch_to", "cookie_management", "key_constant"]);
  });
});
