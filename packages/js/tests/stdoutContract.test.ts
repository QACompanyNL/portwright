import { describe, it, expect } from "vitest";
import { writeFileSync } from "node:fs";
import { join } from "node:path";
import { runCli, makeTmpDir, parseContractLines, groupIntoPatterns } from "./helpers.js";

describe("success contract shape", () => {
  it.each([".js", ".ts"])("prints the 5 header lines in order for a %s input", (ext) => {
    const dir = makeTmpDir();
    const input = join(dir, `sample${ext}`);
    writeFileSync(input, "// nothing to convert yet\n");

    const { stdout, status } = runCli(["convert", input], dir);

    expect(status).toBe(0);
    const pairs = parseContractLines(stdout);
    expect(pairs.slice(0, 5).map(([k]) => k)).toEqual([
      "status",
      "input",
      "output",
      "conversions",
      "unconverted",
    ]);
    expect(pairs[0]).toEqual(["status", "success"]);
  });

  it("reports zero conversions and zero unconverted for the pass-through pipeline", () => {
    const dir = makeTmpDir();
    const input = join(dir, "sample.ts");
    writeFileSync(input, "const x = 1;\n");

    const { stdout } = runCli(["convert", input], dir);
    const pairs = parseContractLines(stdout);
    const asMap = Object.fromEntries(pairs);

    // NOTE: this pipeline is a no-op pass-through scaffold — update this
    // assertion once the real transformer produces non-zero values/patterns.
    expect(asMap.conversions).toBe("0");
    expect(asMap.unconverted).toBe("0");
    expect(groupIntoPatterns(pairs)).toEqual([]);
  });
});

describe("error contract shape", () => {
  it("emits exactly 3 stdout lines and exit code 1 for a nonexistent file", () => {
    const dir = makeTmpDir();
    const missing = join(dir, "missing.ts");

    const { stdout, status } = runCli(["convert", missing], dir);

    expect(status).toBe(1);
    const pairs = parseContractLines(stdout);
    expect(pairs.map(([k]) => k)).toEqual(["status", "input", "error"]);
    expect(pairs[0]).toEqual(["status", "error"]);
  });

  it("emits the 3-line error shape for a directory passed as input", () => {
    const dir = makeTmpDir();

    const { stdout, status } = runCli(["convert", dir], dir);

    expect(status).toBe(1);
    const pairs = parseContractLines(stdout);
    expect(pairs.map(([k]) => k)).toEqual(["status", "input", "error"]);
  });

  it("emits the 3-line error shape for an unsupported extension", () => {
    const dir = makeTmpDir();
    const input = join(dir, "sample.py");
    writeFileSync(input, "print('hi')\n");

    const { stdout, status } = runCli(["convert", input], dir);

    expect(status).toBe(1);
    const pairs = parseContractLines(stdout);
    expect(pairs.map(([k]) => k)).toEqual(["status", "input", "error"]);
    expect(pairs[2][1]).toContain(".py");
  });
});

describe("stdout/stderr separation", () => {
  it("never leaks decorative output (ANSI codes, emoji) into stdout", () => {
    const dir = makeTmpDir();
    const input = join(dir, "sample.ts");
    writeFileSync(input, "const x = 1;\n");

    const { stdout, stderr } = runCli(["convert", input], dir);

    expect(stdout).not.toMatch(/\x1b\[/);
    expect(stdout).not.toMatch(/[✅⚠️❌]/u);
    expect(stderr.length).toBeGreaterThan(0);
  });
});
