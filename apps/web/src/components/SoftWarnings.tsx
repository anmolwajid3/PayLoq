import type { CheckRow } from "../api";
import type { Lang } from "../i18n";
import { t } from "../i18n";
import { issueExplanation, issueTitle, type CheckIssue } from "../lib/issueText";

export type SoftWarning = {
  code: string;
  severity?: string;
  message_fi?: string;
  message_en?: string;
  message?: string;
};

type Props = {
  warnings: SoftWarning[];
  lang: Lang;
  title?: string;
  hint?: string;
};

export function SoftWarnings({ warnings, lang, title, hint }: Props) {
  if (!warnings.length) return null;
  return (
    <div className="soft-banner" role="status">
      <div className="soft-banner-head">
        <strong>{title || t("softWarnings", lang)}</strong>
        <span className="muted">{hint || t("softWarningsHint", lang)}</span>
      </div>
      <ul className="soft-list">
        {warnings.map((w) => {
          const msg =
            (lang === "fi" ? w.message_fi : w.message_en) ||
            w.message ||
            w.message_en ||
            w.message_fi ||
            w.code;
          return (
            <li key={w.code + msg}>{msg}</li>
          );
        })}
      </ul>
    </div>
  );
}

function IssueRow({ issue, lang, kind }: { issue: CheckIssue; lang: Lang; kind: "error" | "warning" | "note" }) {
  const tag =
    kind === "error" ? t("severityError", lang) : kind === "warning" ? t("severityWarning", lang) : t("severityInfo", lang);
  const explanation = issueExplanation(issue);
  return (
    <div className={`issue ${kind}`}>
      <span className={`issue-tag${kind === "warning" ? " warn" : kind === "note" ? " note" : ""}`}>{tag}</span>
      <span className="issue-title">{issueTitle(issue, lang)}</span>
      {explanation && <p className="issue-explanation">{explanation}</p>}
      <details className="issue-tech">
        <summary>{t("technicalDetails", lang)}</summary>
        <code>{issue.code}</code> {issue.message}
      </details>
    </div>
  );
}

const STATUS_KEY = {
  pass: "checkPass",
  warning: "checkWarning",
  fail: "checkFail",
  skipped: "checkSkipped",
} as const;

export function Checklist({ rows, lang }: { rows: CheckRow[]; lang: Lang }) {
  const ran = rows.filter((row) => row.status !== "skipped");
  const passed = ran.filter((row) => row.status !== "fail").length;
  return (
    <details className="checklist" open={ran.some((row) => row.status === "fail")}>
      <summary>
        {t("checklistTitle", lang)
          .replace("{passed}", String(passed))
          .replace("{total}", String(ran.length))}
      </summary>
      <table className="data-table compact">
        <tbody>
          {rows.map((row) => (
            <tr key={row.rule_id} className={`check-${row.status}`}>
              <td>{lang === "fi" ? row.title_fi : row.title_en}</td>
              <td>{t(STATUS_KEY[row.status], lang)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}

export function ValidationPanel({
  issues,
  checklist,
  lang,
}: {
  issues: CheckIssue[];
  checklist?: CheckRow[];
  lang: Lang;
}) {
  const errors = issues.filter((i) => i.severity === "error");
  const warnings = issues.filter((i) => i.severity === "warning");
  // Notes explain expected behaviour (e.g. a profitable business that still runs out
  // of cash); they are neither problems nor checks to fix.
  const notes = issues.filter((i) => i.severity !== "error" && i.severity !== "warning");

  return (
    <div className="panel">
      <h3>{t("validation", lang)}</h3>
      {!issues.length && <p className="status-ok">{t("noIssues", lang)}</p>}
      {checklist && checklist.length > 0 && <Checklist rows={checklist} lang={lang} />}

      {errors.length > 0 && (
        <div className="issue-group">
          <h4>{t("validationErrors", lang)}</h4>
          {errors.map((issue) => (
            <IssueRow key={`${issue.code}-${issue.message}`} issue={issue} lang={lang} kind="error" />
          ))}
        </div>
      )}

      {warnings.length > 0 && (
        <div className="issue-group">
          <h4>{t("validationWarnings", lang)}</h4>
          {warnings.map((issue) => (
            <IssueRow key={`${issue.code}-${issue.message}`} issue={issue} lang={lang} kind="warning" />
          ))}
        </div>
      )}

      {notes.length > 0 && (
        <div className="issue-group">
          <h4>{t("validationNotes", lang)}</h4>
          {notes.map((issue) => (
            <IssueRow key={`${issue.code}-${issue.message}`} issue={issue} lang={lang} kind="note" />
          ))}
        </div>
      )}
    </div>
  );
}
