import { describe, it, expect } from "vitest";
import { writeFileSync, readFileSync, existsSync } from "node:fs";
import { join } from "node:path";
import { appendFileResult } from "../src/reporting/reportWriter.js";
import { runCli, makeTmpDir } from "./helpers.js";

describe("appendFileResult", () => {
  it("creates the report file with a header on first call", () => {
    const dir = makeTmpDir();
    const reportPath = join(dir, "migration_report.md");

    appendFileResult(reportPath, "foo.ts", 0, []);

    const content = readFileSync(reportPath, "utf-8");
    expect(content).toContain("# Migration Report");
    expect(content).toContain("## foo.ts");
  });

  it("appends a second section without duplicating the header", () => {
    const dir = makeTmpDir();
    const reportPath = join(dir, "migration_report.md");

    appendFileResult(reportPath, "foo.ts", 0, []);
    appendFileResult(reportPath, "bar.ts", 0, []);

    const content = readFileSync(reportPath, "utf-8");
    expect(content.match(/# Migration Report/g)?.length).toBe(1);
    expect(content).toContain("## foo.ts");
    expect(content).toContain("## bar.ts");
  });
});

describe("--report flag via the CLI", () => {
  it("produces a report file mentioning the converted input, not silently ignored", () => {
    const dir = makeTmpDir();
    const input = join(dir, "foo.ts");
    const reportPath = join(dir, "custom_report.md");
    writeFileSync(input, "const x = 1;\n");

    const { status } = runCli(["convert", input, "--report", reportPath], dir);

    expect(status).toBe(0);
    expect(existsSync(reportPath)).toBe(true);
    expect(readFileSync(reportPath, "utf-8")).toContain(input);
  });
});
