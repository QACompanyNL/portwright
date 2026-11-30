import type { UnconvertedPattern } from "../reporting/models.js";
import { transform } from "../ast_engine/transformer.js";

export interface ConversionResult {
  code: string;
  unconvertedPatterns: UnconvertedPattern[];
  astStats: Record<string, number> | null;
  conversions: number;
}

export interface ConvertOptions {
  filePath?: string;
}

export function convert(code: string, _options: ConvertOptions = {}): ConversionResult {
  const result = transform(code);
  const conversions = Object.values(result.stats).reduce((sum, count) => sum + count, 0);

  return {
    code: result.code,
    unconvertedPatterns: result.unconvertedPatterns,
    astStats: { ...result.stats },
    conversions,
  };
}
