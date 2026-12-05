import type { Lang } from "../i18n";

/** A validation issue as the API sends it: technical code and message plus plain titles. */
export type CheckIssue = {
  code: string;
  message: string;
  severity: string;
  title_en?: string;
  title_fi?: string;
  /** The message, when it is already a plain sentence worth showing. */
  explanation?: string | null;
};

/** What a person should read for an issue: never the code or a technical message. */
export function issueTitle(issue: CheckIssue, lang: Lang): string {
  const title = lang === "fi" ? issue.title_fi || issue.title_en : issue.title_en || issue.title_fi;
  return title || issue.explanation || issue.message;
}

/** The plain explanation under the title, if it adds anything. */
export function issueExplanation(issue: CheckIssue): string | null {
  const text = (issue.explanation || "").trim();
  return text && text !== issue.title_en ? text : null;
}
