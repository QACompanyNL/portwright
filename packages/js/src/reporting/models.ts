export interface UnconvertedPattern {
  patternType: string;
  codeSnippet: string;
  lineNumbers: number[] | null;
  suggestedFix: string;
  docsUrl: string | null;
}

export function makeUnconvertedPattern(
  fields: Pick<UnconvertedPattern, "patternType" | "codeSnippet"> &
    Partial<Pick<UnconvertedPattern, "lineNumbers" | "suggestedFix" | "docsUrl">>
): UnconvertedPattern {
  return {
    lineNumbers: null,
    suggestedFix: "",
    docsUrl: null,
    ...fields,
  };
}
