import { useEffect, useState } from "react";
import * as api from "../api";
import { t, type Lang } from "../i18n";

type Props = {
  lang: Lang;
  value: boolean | null;
  onChange: (next: boolean) => void;
};

/**
 * "Claude judges the answers" for one generate. Ticked by default when the
 * OpenRouter key is set, so a restart of the server does not switch it off.
 */
export function JudgeChoice({ lang, value, onChange }: Props) {
  const [keySet, setKeySet] = useState<boolean | null>(null);

  useEffect(() => {
    let alive = true;
    api
      .getJudgeStatus()
      .then((status) => {
        if (!alive) return;
        setKeySet(status.key_set);
        if (value === null) onChange(status.key_set);
      })
      .catch(() => {
        if (alive) setKeySet(null);
      });
    return () => {
      alive = false;
    };
    // Only on open: the parent's choice wins after the first answer.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <label className="check-row gen-compare">
      <input
        type="checkbox"
        checked={Boolean(value)}
        disabled={keySet === false}
        onChange={(e) => onChange(e.target.checked)}
      />
      <span>
        {t("genJudge", lang)}
        <span className="field-hint">
          {keySet === false ? t("genJudgeNoKey", lang) : t("genJudgeHint", lang)}
        </span>
      </span>
    </label>
  );
}
