import { useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import * as api from "../api";
import type { CompanySession } from "../api";
import { useAuth } from "../auth";
import { Markdown } from "../components/Markdown";
import { t, type Lang } from "../i18n";

type Problem = { title: string; body: string; details: string[] };

/** A 422 means the answer checker withheld the model's answer; say that plainly. */
function describeError(err: unknown, lang: Lang): Problem {
  const message = err instanceof Error ? err.message : String(err);
  if (err instanceof api.ApiError && err.status === 422) {
    const details = Array.from(
      new Set(
        message
          .split(/;\s+/)
          .map((item) => item.trim())
          .filter(Boolean),
      ),
    );
    return {
      title: t("answerWithheldTitle", lang),
      body: t("answerWithheldBody", lang),
      details,
    };
  }
  return { title: t("error", lang), body: message, details: [] };
}

function ProblemNotice({
  problem,
  lang,
  onRetry,
  onDismiss,
}: {
  problem: Problem;
  lang: Lang;
  onRetry?: () => void;
  onDismiss: () => void;
}) {
  return (
    <div className="notice notice-warn" role="alert">
      <div className="notice-text">
        <strong>{problem.title}</strong>
        <p>{problem.body}</p>
        {problem.details.length > 0 && (
          <details className="notice-details">
            <summary>
              {t("showDetails", lang)} ({problem.details.length})
            </summary>
            <ul>
              {problem.details.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          </details>
        )}
      </div>
      <div className="notice-actions">
        {onRetry && (
          <button className="btn btn-small" type="button" onClick={onRetry}>
            {t("tryAgain", lang)}
          </button>
        )}
        <button className="btn btn-small btn-ghost" type="button" onClick={onDismiss}>
          {t("dismiss", lang)}
        </button>
      </div>
    </div>
  );
}

function Thinking({ label }: { label: string }) {
  return (
    <div className="thinking" role="status" aria-live="polite">
      <span className="thinking-dots" aria-hidden="true">
        <span />
        <span />
        <span />
      </span>
      {label}
    </div>
  );
}

export function CompanyDataPage() {
  const { lang } = useAuth();
  const [session, setSession] = useState<CompanySession | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [question, setQuestion] = useState("");
  const [files, setFiles] = useState<FileList | null>(null);
  const [pickerKey, setPickerKey] = useState(0);
  const [reportBusy, setReportBusy] = useState(false);
  const [reportProblem, setReportProblem] = useState<Problem | null>(null);
  const [pending, setPending] = useState<string | null>(null);
  const [chatProblem, setChatProblem] = useState<{ question: string; problem: Problem } | null>(
    null,
  );
  const logEnd = useRef<HTMLDivElement | null>(null);

  const refresh = useCallback(() => {
    api
      .getCompanySession()
      .then(setSession)
      .catch(() => setSession(null));
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const chatLength = session?.chat.length ?? 0;
  useEffect(() => {
    logEnd.current?.scrollIntoView?.({ block: "nearest", behavior: "smooth" });
  }, [chatLength, pending, chatProblem]);

  const working = busy || reportBusy || pending !== null;

  async function onUpload(e: FormEvent) {
    e.preventDefault();
    if (!files || files.length === 0) {
      setError(lang === "fi" ? "Valitse tiedosto(t)." : "Pick file(s).");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const next = await api.uploadCompanyFiles(Array.from(files));
      setSession(next);
      setReportProblem(null);
      setChatProblem(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Error");
    } finally {
      setBusy(false);
    }
  }

  async function onReport() {
    setReportBusy(true);
    setReportProblem(null);
    try {
      const res = await api.companySituationReport({ language: lang });
      setSession(res.session);
    } catch (err) {
      setReportProblem(describeError(err, lang));
    } finally {
      setReportBusy(false);
    }
  }

  async function ask(text: string) {
    const trimmed = text.trim();
    if (!trimmed) return;
    setPending(trimmed);
    setChatProblem(null);
    setQuestion("");
    try {
      const res = await api.companyChat({ question: trimmed, language: lang });
      setSession(res.session);
    } catch (err) {
      setChatProblem({ question: trimmed, problem: describeError(err, lang) });
    } finally {
      setPending(null);
    }
  }

  function onChat(e: FormEvent) {
    e.preventDefault();
    void ask(question);
  }

  function onQuestionKey(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      if (!working) void ask(question);
    }
  }

  async function onDiscard() {
    setBusy(true);
    setError(null);
    try {
      await api.discardCompanySession();
      setSession(null);
      setFiles(null);
      setPickerKey((key) => key + 1);
      setReportProblem(null);
      setChatProblem(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Error");
    } finally {
      setBusy(false);
    }
  }

  async function onPdf() {
    if (!session) return;
    const { exportCompanyChatPdf } = await import("../lib/exportCompanyChatPdf");
    exportCompanyChatPdf(session, lang);
  }

  return (
    <div className="company-page">
      <div className="section-head">
        <div>
          <h1>{t("companyData", lang)}</h1>
          <p className="muted">{t("companyDataHint", lang)}</p>
        </div>
      </div>
      {error && <div className="error-banner">{error}</div>}

      <form className="form" onSubmit={onUpload}>
        <label>
          {t("uploadFiles", lang)}
          <input
            key={pickerKey}
            type="file"
            multiple
            accept=".xlsx,.xlsm,.csv,.json"
            onChange={(e) => setFiles(e.target.files)}
          />
          <span className="field-hint">{t("uploadFilesHint", lang)}</span>
        </label>
        <button className="btn btn-primary" type="submit" disabled={working}>
          {busy ? t("loading", lang) : t("upload", lang)}
        </button>
      </form>

      {session && (
        <div className="panel company-session">
          <div className="company-session-head">
            <div>
              <h3>{t("sessionActive", lang)}</h3>
              <p className="muted company-meta">
                {t("expiresIn", lang)}: {Math.round(session.ttl_remaining_s / 60)} min
                {session.model ? ` · ${t("chatUsesModel", lang)} ${session.model}` : ""}
              </p>
              <ul className="file-chips" aria-label={t("sessionFiles", lang)}>
                {session.filenames.map((name) => (
                  <li key={name} className="file-chip">
                    {name}
                  </li>
                ))}
              </ul>
            </div>
            <div className="artifact-list">
              <button className="btn" type="button" disabled={working} onClick={onPdf}>
                {t("exportChatPdf", lang)}
              </button>
              <button className="btn btn-ghost" type="button" disabled={working} onClick={onDiscard}>
                {t("discardSession", lang)}
              </button>
            </div>
          </div>

          <section className="company-card" aria-labelledby="report-title">
            <header className="company-card-head">
              <h3 id="report-title">{t("situationReport", lang)}</h3>
              <button
                className="btn btn-primary btn-small"
                type="button"
                disabled={working}
                onClick={onReport}
              >
                {reportBusy
                  ? t("loading", lang)
                  : session.situation_report
                    ? t("reportRegenerate", lang)
                    : t("reportCreate", lang)}
              </button>
            </header>
            {reportProblem && (
              <ProblemNotice
                problem={reportProblem}
                lang={lang}
                onRetry={working ? undefined : onReport}
                onDismiss={() => setReportProblem(null)}
              />
            )}
            {reportBusy ? (
              <Thinking label={t("reportWriting", lang)} />
            ) : session.situation_report ? (
              <Markdown className="report-body" text={session.situation_report} />
            ) : (
              <p className="muted company-empty">{t("reportEmpty", lang)}</p>
            )}
          </section>

          <section className="company-card" aria-labelledby="chat-title">
            <header className="company-card-head">
              <h3 id="chat-title">{t("chatTitle", lang)}</h3>
            </header>
            <div className="chat-log company-chat-log">
              {session.chat.length === 0 && !pending && !chatProblem && (
                <p className="muted company-empty">{t("companyChatEmpty", lang)}</p>
              )}
              {session.chat.map((turn, i) =>
                turn.role === "user" ? (
                  <div key={`${turn.at}-${i}`} className="chat-bubble chat-bubble-user">
                    <span className="chat-who">{t("you", lang)}</span>
                    <p>{turn.content}</p>
                  </div>
                ) : (
                  <div key={`${turn.at}-${i}`} className="chat-bubble chat-bubble-assistant">
                    <span className="chat-who">{t("answer", lang)}</span>
                    <Markdown text={turn.content} />
                  </div>
                ),
              )}
              {(pending ?? chatProblem?.question) && (
                <div className="chat-bubble chat-bubble-user chat-bubble-pending">
                  <span className="chat-who">{t("you", lang)}</span>
                  <p>{pending ?? chatProblem?.question}</p>
                </div>
              )}
              {pending && <Thinking label={t("thinking", lang)} />}
              {chatProblem && !pending && (
                <ProblemNotice
                  problem={chatProblem.problem}
                  lang={lang}
                  onRetry={working ? undefined : () => void ask(chatProblem.question)}
                  onDismiss={() => setChatProblem(null)}
                />
              )}
              <div ref={logEnd} />
            </div>

            <form className="company-composer" onSubmit={onChat}>
              <label className="sr-only" htmlFor="company-question">
                {t("companyAsk", lang)}
              </label>
              <textarea
                id="company-question"
                value={question}
                placeholder={t("companyAskPlaceholder", lang)}
                onChange={(e) => setQuestion(e.target.value)}
                onKeyDown={onQuestionKey}
                rows={2}
              />
              <button className="btn btn-primary" type="submit" disabled={working || !question.trim()}>
                {t("ask", lang)}
              </button>
            </form>
          </section>
        </div>
      )}
    </div>
  );
}
