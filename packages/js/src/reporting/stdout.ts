import type { UnconvertedPattern } from "./models.js";

export interface SuccessContractInput {
  inputPath: string;
  outputPath: string;
  conversions: number;
  unconvertedPatterns: UnconvertedPattern[];
}

/**
 * Prints the `status: success` contract to stdout — see spec/stdout-contract.md.
 * Exact line sequence; do not reorder, do not add lines.
 */
export function printSuccess(
  result: SuccessContractInput,
  stdout: NodeJS.WritableStream = process.stdout
): void {
  const write = (line: string): void => {
    stdout.write(line + "\n");
  };

  write("status: success");
  write(`input: ${result.inputPath}`);
  write(`output: ${result.outputPath}`);
  write(`conversions: ${result.conversions}`);
  write(`unconverted: ${result.unconvertedPatterns.length}`);

  for (const pattern of result.unconvertedPatterns) {
    write(`pattern: ${pattern.patternType}`);
    if (pattern.lineNumbers?.length) {
      for (const line of pattern.lineNumbers) {
        write(`line: ${line}`);
      }
    }
    write(`snippet: ${pattern.codeSnippet.trim()}`);
    if (pattern.suggestedFix) {
      write(`fix: ${pattern.suggestedFix}`);
    }
    if (pattern.docsUrl) {
      write(`docs: ${pattern.docsUrl}`);
    }
  }
}

/**
 * Prints the exact 3-line `status: error` contract to stdout — nothing else.
 * Caller is responsible for exiting with a non-zero code afterward.
 */
export function printError(
  inputPath: string,
  errorDetail: string,
  stdout: NodeJS.WritableStream = process.stdout
): void {
  const write = (line: string): void => {
    stdout.write(line + "\n");
  };
  write("status: error");
  write(`input: ${inputPath}`);
  write(`error: ${errorDetail}`);
}
