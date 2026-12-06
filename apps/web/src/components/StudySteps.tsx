import { useEffect, useState } from "react";
import { NavLink } from "react-router-dom";
import * as api from "../api";
import type { ReviewPayload } from "../api";
import { t } from "../i18n";

type Lang = "fi" | "en";

/**
 * The model comparison is one study in three steps: run the comparison, spot-check
 * samples, read the report. Shown at the top of each of the three pages.
 */
export function StudySteps({ lang, review }: { lang: Lang; review?: ReviewPayload | null }) {
  const [fetched, setFetched] = useState<ReviewPayload | null>(null);

  useEffect(() => {
    if (review !== undefined) return;
    let cancelled = false;
    Promise.resolve(api.getReview?.())
      .then((payload) => {
        if (!cancelled && payload) setFetched(payload);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [review]);

  const data = review ?? fetched;
  const hasResults = Boolean(data && (data.answers.length > 0 || data.benchmark_finished_at));
  const total = data ? data.answers.length + data.data.length : 0;
  const checked = data ? data.summary.answers_reviewed + data.summary.data_reviewed : 0;

  const steps = [
    {
      to: "/scorecards",
      title: t("stepCompare", lang),
      status: hasResults ? t("stepDone", lang) : t("stepStart", lang),
      done: hasResults,
    },
    {
      to: "/spotcheck",
      title: t("stepSpotcheck", lang),
      status: !hasResults
        ? t("stepAfterCompare", lang)
        : t("stepChecked", lang).replace("{n}", String(checked)).replace("{total}", String(total)),
      done: hasResults && total > 0 && checked >= total,
    },
    {
      to: "/report",
      title: t("stepReport", lang),
      status: hasResults ? t("stepReady", lang) : t("stepAfterCompare", lang),
      done: false,
    },
  ];

  return (
    <nav className="study-steps" aria-label={t("studyTitle", lang)}>
      {steps.map((step, index) => (
        <NavLink
          key={step.to}
          to={step.to}
          className={({ isActive }) =>
            ["study-step", isActive ? "is-current" : "", step.done ? "is-done" : ""]
              .filter(Boolean)
              .join(" ")
          }
        >
          <span className="study-num">{step.done ? "✓" : index + 1}</span>
          <span className="study-text">
            <strong>{step.title}</strong>
            <small>{step.status}</small>
          </span>
        </NavLink>
      ))}
    </nav>
  );
}
