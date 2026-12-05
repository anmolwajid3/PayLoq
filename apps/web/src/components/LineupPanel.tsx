import { useEffect, useState } from "react";
import * as api from "../api";
import type { LineupEntry } from "../api";
import { t } from "../i18n";
import { formatScore } from "../lib/scoreFormat";

/** The three models a new run compares (small, mid-size, finance-tuned) and the judge. */
export function LineupPanel({ lang }: { lang: "fi" | "en" }) {
  const [lineup, setLineup] = useState<LineupEntry[] | null>(null);
  const [judge, setJudge] = useState("");
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    api
      .getLineup()
      .then((payload) => {
        if (cancelled) return;
        setLineup(payload.lineup);
        setJudge(payload.judge);
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  if (failed) return null;
  return (
    <section className="side-by-side">
      <h3>{t("lineupTitle", lang)}</h3>
      <p className="muted">{t("lineupHint", lang)}</p>
      {lineup == null ? (
        <p className="muted">{t("loading", lang)}</p>
      ) : lineup.length === 0 ? (
        <p className="muted">{t("lineupNone", lang)}</p>
      ) : (
        <ol>
          {lineup.map((item) => (
            <li key={item.slot}>
              <strong>{lang === "fi" ? item.slot_label_fi : item.slot_label_en}:</strong>{" "}
              <code>{item.model}</code>
              <span className="muted">
                {" "}
                · {lang === "fi" ? item.reason_fi : item.reason_en}
                {item.score != null ? ` (${formatScore(item.score, lang)})` : ""}
              </span>
            </li>
          ))}
        </ol>
      )}
      {judge && (
        <p className="muted">
          {t("lineupJudge", lang)}: <code>{judge}</code>
        </p>
      )}
    </section>
  );
}
