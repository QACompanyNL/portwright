import { spawnSync } from "node:child_process";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const CLI_PATH = join(dirname(fileURLToPath(import.meta.url)), "..", "dist", "cli", "main.js");

export interface CliResult {
  stdout: string;
  stderr: string;
  status: number | null;
}

export function runCli(args: string[], cwd?: string): CliResult {
  const result = spawnSync(process.execPath, [CLI_PATH, ...args], {
    cwd,
    encoding: "utf-8",
  });
  return { stdout: result.stdout, stderr: result.stderr, status: result.status };
}

export function makeTmpDir(): string {
  return mkdtempSync(join(tmpdir(), "portwright-js-test-"));
}

/** Splits stdout into `[key, value][]` pairs, first `": "` only — same rule as the contract. */
export function parseContractLines(stdout: string): [string, string][] {
  return stdout
    .split("\n")
    .filter((line) => line.length > 0)
    .map((line) => {
      const idx = line.indexOf(": ");
      return [line.slice(0, idx), line.slice(idx + 2)];
    });
}

export interface PatternGroup {
  pattern: string;
  lines: string[];
  snippet: string;
  fix?: string;
  docs?: string;
}

/** Groups parsed contract lines after the 5 success header lines into per-pattern groups. */
export function groupIntoPatterns(pairs: [string, string][]): PatternGroup[] {
  const groups: PatternGroup[] = [];
  let current: PatternGroup | null = null;

  for (const [key, value] of pairs) {
    if (key === "pattern") {
      current = { pattern: value, lines: [], snippet: "" };
      groups.push(current);
    } else if (current) {
      if (key === "line") current.lines.push(value);
      else if (key === "snippet") current.snippet = value;
      else if (key === "fix") current.fix = value;
      else if (key === "docs") current.docs = value;
    }
  }

  return groups;
}
