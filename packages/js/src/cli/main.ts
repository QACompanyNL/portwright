#!/usr/bin/env node
import { Command } from "commander";
import { existsSync, statSync, readFileSync, writeFileSync } from "node:fs";
import { extname, basename, dirname, join } from "node:path";
import { convert, type ConversionResult } from "../pipeline/converter.js";
import { printSuccess, printError } from "../reporting/stdout.js";
import { appendFileResult } from "../reporting/reportWriter.js";

const SUPPORTED_EXTENSIONS = new Set([".js", ".ts", ".mjs", ".cjs"]);

function emitError(inputPath: string, errorDetail: string, stderrMessage?: string): never {
  printError(inputPath, errorDetail);
  process.stderr.write(`\x1b[31m❌ ${stderrMessage ?? errorDetail}\x1b[0m\n`);
  process.exit(1);
}

function defaultOutputPath(inputPath: string): string {
  // Mirror Python's `input_path.with_stem(f"{stem}_playwright")`.
  const ext = extname(inputPath);
  const dir = dirname(inputPath);
  const stem = basename(inputPath, ext);
  return join(dir, `${stem}_playwright${ext}`);
}

function getPackageVersion(): string {
  const pkgUrl = new URL("../../package.json", import.meta.url);
  const pkg = JSON.parse(readFileSync(pkgUrl, "utf-8")) as { version: string };
  return pkg.version;
}

const program = new Command();
program.name("portwright-js").description("Selenium (JS/TS) to Playwright converter (experimental: review the output closely)");

program
  .command("convert")
  .description("Convert a single Selenium (JS/TS) file to Playwright")
  .argument("<input>", "Selenium file to convert (.js, .ts, .mjs, .cjs)")
  .argument("[output]", "Output file (optional, defaults to {stem}_playwright{ext})")
  .option("--report <path>", "Path to the append-only migration report", "migration_report.md")
  .option("-v, --verbose", "Show detailed conversion statistics", false)
  .action((inputArg: string, outputArg: string | undefined, opts: { report: string; verbose: boolean }) => {
    if (!existsSync(inputArg)) {
      emitError(inputArg, `File not found: ${inputArg}`);
    }
    if (!statSync(inputArg).isFile()) {
      emitError(inputArg, `Expected a file, got a directory: ${inputArg}`);
    }
    const ext = extname(inputArg);
    if (!SUPPORTED_EXTENSIONS.has(ext)) {
      emitError(
        inputArg,
        `Unsupported file type: ${ext} (supported: ${[...SUPPORTED_EXTENSIONS].join(", ")})`
      );
    }

    const outputPath = outputArg ?? defaultOutputPath(inputArg);
    const original = readFileSync(inputArg, "utf-8");

    let result: ConversionResult;
    try {
      result = convert(original, { filePath: inputArg });
    } catch (e) {
      const message = e instanceof Error ? e.message : String(e);
      emitError(inputArg, message, `Failed to convert ${inputArg}: ${message}`);
    }

    writeFileSync(outputPath, result.code, "utf-8");

    appendFileResult(opts.report, inputArg, result.conversions, result.unconvertedPatterns);

    printSuccess({
      inputPath: inputArg,
      outputPath,
      conversions: result.conversions,
      unconvertedPatterns: result.unconvertedPatterns,
    });

    process.stderr.write(`\x1b[32m✅ Converted ${inputArg} → ${outputPath}\x1b[0m\n`);
    if (opts.verbose && result.astStats) {
      for (const [key, count] of Object.entries(result.astStats)) {
        if (count > 0) process.stderr.write(`   ${key}: ${count}\n`);
      }
    }
    if (result.unconvertedPatterns.length > 0) {
      process.stderr.write(
        `\x1b[33m⚠️  ${result.unconvertedPatterns.length} pattern(s) need manual review\x1b[0m\n`
      );
    }
  });

program
  .command("version")
  .description("Show version information")
  .action(() => {
    console.log(`portwright-js ${getPackageVersion()}`);
  });

// Known deviation from the Python contract: Commander exits 1 (not Click's 2)
// on a missing required argument. Not covered by the stdout contract's tests
// today; `.exitOverride()` could force parity later if it matters.
program.parseAsync(process.argv);
