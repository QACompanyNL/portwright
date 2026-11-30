import { describe, it, expect } from "vitest";
import { writeFileSync, readFileSync, existsSync } from "node:fs";
import { join } from "node:path";
import { runCli, makeTmpDir, parseContractLines } from "./helpers.js";

describe("output path resolution", () => {
  it("defaults to {stem}_playwright{ext} when no output arg is given", () => {
    const dir = makeTmpDir();
    const input = join(dir, "foo.ts");
    writeFileSync(input, "const x = 1;\n");

    const { status } = runCli(["convert", input], dir);

    expect(status).toBe(0);
    const expectedOutput = join(dir, "foo_playwright.ts");
    expect(existsSync(expectedOutput)).toBe(true);
  });

  it("honors an explicit output path argument", () => {
    const dir = makeTmpDir();
    const input = join(dir, "foo.ts");
    const output = join(dir, "custom_output.ts");
    writeFileSync(input, "const x = 1;\n");

    const { status } = runCli(["convert", input, output], dir);

    expect(status).toBe(0);
    expect(existsSync(output)).toBe(true);
  });
});

describe("pass-through content fidelity", () => {
  it("round-trips input content byte-for-byte, including odd whitespace and comments", () => {
    const dir = makeTmpDir();
    const input = join(dir, "foo.ts");
    const output = join(dir, "foo_playwright.ts");
    const content = "// a comment\n\tconst   x =  1;  \n\n\n// trailing\n";
    writeFileSync(input, content);

    runCli(["convert", input], dir);

    expect(readFileSync(output, "utf-8")).toBe(content);
  });
});

describe("--verbose flag", () => {
  it("does not appear in or alter stdout contract shape", () => {
    const dir = makeTmpDir();
    const input = join(dir, "foo.ts");
    writeFileSync(input, "const x = 1;\n");

    const { stdout, status } = runCli(["convert", input, "--verbose"], dir);

    expect(status).toBe(0);
    const pairs = parseContractLines(stdout);
    expect(pairs.slice(0, 5).map(([k]) => k)).toEqual([
      "status",
      "input",
      "output",
      "conversions",
      "unconverted",
    ]);
  });
});

describe("supported extensions", () => {
  it.each([".js", ".ts", ".mjs", ".cjs"])("accepts %s inputs without an error contract", (ext) => {
    const dir = makeTmpDir();
    const input = join(dir, `foo${ext}`);
    writeFileSync(input, "const x = 1;\n");

    const { stdout, status } = runCli(["convert", input], dir);

    expect(status).toBe(0);
    expect(parseContractLines(stdout)[0]).toEqual(["status", "success"]);
  });
});
