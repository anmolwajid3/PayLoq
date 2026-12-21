import type { CheckIssue } from "./lib/issueText";
const API_BASE = import.meta.env.VITE_API_BASE?.replace(/\/$/, "") || "";

export type Scenario = {
  id: number;
  slug: string;
  title_fi: string;
  title_en: string;
  description_fi: string;
  description_en: string;
  behaviour_profile: string;
  behaviour_fi: string;
  behaviour_en: string;
  is_preset: boolean;
  input_json: Record<string, unknown>;
  created_at: string;
  updated_at: string;
};

export type Run = {
  id: number;
  scenario_id: number | null;
  scenario_slug?: string | null;
  source: string;
  llm_adapter: string;
  llm_model: string | null;
  llm_fallback_note: string | null;
  seed: number;
  status: string;
  error_message: string | null;
  artifact_dir: string | null;
  validation_ok: boolean | null;
  /** The scenario is broken on purpose and the checks caught it (not an error). */
  intended_failure?: { codes: string[]; en: string; fi: string } | null;
  validation_json: {
    ok: boolean;
    issues: CheckIssue[];
    checklist?: CheckRow[];
  } | null;
  pack_summary: {
    scenario?: string;
    months?: number;
    as_of?: string;
    last_cash?: number;
    last_revenue?: number;
    open_invoices?: number;
    balance_history?: { date: string; balance: number }[];
    projection?: {
      week: number;
      week_end: string;
      sales_inflow: number;
      purchase_outflow: number;
      projected_balance: number;
    }[];
    description?: { fi: string; en: string };
    language?: "fi" | "en" | string;
    parameters?: Record<string, unknown>;
    options?: Record<string, unknown>;
    field_summary?: {
      input_name: string;
      output_location: string;
      label: string;
      label_en?: string;
      label_fi?: string;
      value: unknown;
      display: string;
      display_en?: string;
      display_fi?: string;
      source?: string | null;
      format?: string;
    }[];
    descriptive_texts?: {
      source: "model" | "mixed" | "built_in" | "saved";
      written_by: string | null;
      replaced: number;
      reason: string | null;
    };
    nl_soft_warnings?: {
      code: string;
      severity?: string;
      message_fi?: string;
      message_en?: string;
      message?: string;
    }[];
    leaves_out_heading?: string;
    /** What the user changed in a ready-made scenario before generating it. */
    changes?: RunChange[];
    what_this_forecast_leaves_out?: string[];
    assumed_values?: { field: string; value: unknown; source: string }[];
    reference_only?: { field: string; value: unknown; label: string }[];
    overdue_sales?: {
      label: string;
      amount_eur: number;
      week_1_inflow_eur?: number | null;
      source: string;
      shown_separately: boolean;
    };
  } | null;
  from_text: string | null;
  created_at: string;
  artifacts: string[];
  comparison?: ModelComparison | null;
  progress?: RunProgress | null;
  chat_recommended_model?: string | null;
  chat_default_model?: string | null;
};

export type RunProgress = {
  percent: number;
  stage: string;
  label_en: string;
  label_fi: string;
  done: boolean;
  error?: string | null;
};

export type ModelComparisonRow = {
  model: string;
  parameter_score: number | null;
  reading_score: number | null;
  mom_score: number | null;
  interpretation_score: number | null;
  interpretation_axes?: Record<string, number>;
  fi_quality_score: number | null;
  fi_band?: string;
  latency_ms?: number;
  composite_score?: number;
  status?: string;
  timeout?: boolean;
  excluded_from_ranking?: boolean;
  failed_judge_count?: number;
  interpretation_answer?: string;
  notes?: string;
  score_rationale?: string;
  judge_model?: string | null;
  judge_score?: number | null;
  judge_axes?: Record<string, number>;
  judge_notes?: string;
  judge_panel?: JudgePanelCell[];
  parameter_field_scores?: Record<string, number>;
  /** Place in the judge's side-by-side ranking (1 = best). */
  side_by_side_rank?: number;
  slot?: string;
  slot_label_en?: string;
  slot_label_fi?: string;
  /** Plain reason a model has no scores (timed out, server error, empty answer). */
  failure_reason_en?: string;
  failure_reason_fi?: string;
  tokens_in?: number | null;
  tokens_out?: number | null;
  tokens_total?: number | null;
  /** Memory the model used, as the model server reports it. */
  resource_use?: { memory_gb?: number; gpu_memory_gb?: number; tokens_total?: number | null };
  interpretation_source?: "judge" | "code";
  interpretation_code_score?: number | null;
};

export type MachineDetails = {
  note?: string | null;
  processor?: string | null;
  architecture?: string | null;
  cpu_cores?: number | null;
  memory_gb_visible?: number | null;
  operating_system?: string | null;
  model_server?: string | null;
  model_server_version?: string | null;
  gpu_used?: boolean | null;
};

export type SideBySide = {
  status: "ok" | "failed" | "skipped";
  reason?: string;
  /** Plain reason the judge failed (when status is "failed"). */
  reason_en?: string;
  reason_fi?: string;
  ranking: string[];
  judge?: string;
  compared?: string[];
};

export type JudgePanelCell = {
  judge_model: string;
  score: number | null;
  axes?: Record<string, number>;
  notes?: string;
};

export type JudgeDashboardRow = {
  judge_model: string;
  mean_score: number | null;
  n_scored?: number;
  failed_judge_count?: number;
  is_primary?: boolean;
};

export type ModelComparison = {
  version?: number;
  hardware?: MachineDetails;
  pack_model?: string;
  recommended_model?: string | null;
  judge_model?: string | null;
  judge_name?: string | null;
  judge_in_comparison_set?: boolean;
  failed_judge_count?: number;
  judge_models?: string[];
  judge_dashboard?: JudgeDashboardRow[];
  judge_role?: string;
  judge_skipped?: string | null;
  score_weights?: Record<string, number>;
  models: ModelComparisonRow[];
  skipped?: { model: string; reason: string }[];
  shortlist_default?: string[];
  judge_shortlist_default?: string[];
  fi_band_legend?: Record<string, string>;
  side_by_side?: SideBySide;
};

function authHeaders(): HeadersInit {
  const token = localStorage.getItem("payloq_token");
  return token ? { Authorization: `Bearer ${token}` } : {};
}

/** An HTTP error from the API, with its status so a page can explain it. */
export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...authHeaders(),
      ...(init?.headers || {}),
    },
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = body.detail || JSON.stringify(body);
    } catch {
      /* ignore */
    }
    throw new ApiError(res.status, typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export async function login(username: string, password: string) {
  return request<{
    access_token: string;
    username: string;
    display_name: string;
  }>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ username, password }),
  });
}

export async function logout() {
  return request<{ cleared_company_data: boolean }>("/api/auth/logout", {
    method: "POST",
    body: "{}",
  });
}

export type CompanySession = {
  username: string;
  created_at: number;
  expires_at: number;
  ttl_remaining_s: number;
  filenames: string[];
  notes: string[];
  model: string | null;
  has_figures: boolean;
  figure_summary: Record<string, unknown>;
  situation_report: string | null;
  chat: { role: string; content: string; at: number }[];
};

export async function getCompanySession() {
  return request<CompanySession>("/api/company-data/session");
}

export async function discardCompanySession() {
  return request<{ cleared: boolean }>("/api/company-data/session", {
    method: "DELETE",
  });
}

export async function uploadCompanyFiles(files: File[]) {
  const fd = new FormData();
  for (const f of files) fd.append("files", f);
  const token = localStorage.getItem("payloq_token");
  const res = await fetch(`${API_BASE}/api/company-data/upload`, {
    method: "POST",
    headers: token ? { Authorization: `Bearer ${token}` } : {},
    body: fd,
  });
  if (!res.ok) {
    const detail = await res.text();
    throw new Error(detail || `HTTP ${res.status}`);
  }
  return res.json() as Promise<CompanySession>;
}

export async function companySituationReport(body: {
  language: "fi" | "en";
  ollama_model?: string;
}) {
  return request<{ answer: string; model: string | null; session: CompanySession }>(
    "/api/company-data/situation-report",
    { method: "POST", body: JSON.stringify(body) },
  );
}

export async function companyChat(body: {
  question: string;
  language: "fi" | "en";
  ollama_model?: string;
}) {
  return request<{ answer: string; model: string | null; session: CompanySession }>(
    "/api/company-data/chat",
    { method: "POST", body: JSON.stringify(body) },
  );
}

export type ModelJob = {
  id: string;
  kind: string;
  label: string;
  stoppable: boolean;
  started_at: string;
  stop_requested: boolean;
};

export async function listJobs() {
  return request<{ jobs: ModelJob[] }>("/api/jobs");
}

export async function stopJob(id: string) {
  return request<{ stop_requested: boolean }>(`/api/jobs/${encodeURIComponent(id)}/stop`, {
    method: "POST",
  });
}

export async function me() {
  return request<{ username: string; display_name: string }>("/api/auth/me");
}

export async function listScenarios() {
  return request<Scenario[]>("/api/scenarios");
}

export async function getScenario(slug: string) {
  return request<Scenario>(`/api/scenarios/${encodeURIComponent(slug)}`);
}

export type ScenarioOutcome = {
  seed: number;
  profile: string;
  as_of: string | null;
  checks_ok: boolean;
  deliberately_broken: boolean;
  problems: string[];
  /** The problems in plain language (problems holds the technical messages). */
  problem_titles?: { en: string; fi: string }[];
  expectations: { en: string; fi: string; met: boolean }[];
  months: { month: string; revenue: number; net_result: number; cash: number }[];
  balance_history: { week: number; date: string; balance: number }[];
  projection: { week: number; week_end: string; projected_balance: number }[];
  starting_cash_eur: number | null;
  ending_cash_eur: number;
  target_cash_at_end_eur: number;
  ending_vs_target_eur: number;
  net_result_total_eur: number;
  lowest_month: { month: string; cash: number };
  lowest_projection: { week: number; week_end: string; balance: number } | null;
  first_negative_projection: { week: number; week_end: string; balance: number } | null;
  months_of_cash_left: number | null;
  dso_start_days: number;
  dso_end_days: number | null;
  invoices: {
    sales_count: number;
    purchase_count: number;
    overdue_count: number;
    overdue_eur: number;
    sales_eur: number;
    purchases_eur: number;
  };
  field_summary: {
    input_name: string;
    label_en?: string;
    label_fi?: string;
    label: string;
    value: unknown;
    display: string;
    display_en?: string;
    display_fi?: string;
    source?: string | null;
  }[];
  /** Fields a user may change before generating, with the value used here. */
  editable_fields?: EditableField[];
  /** Only on a preview: what the user's changes did to the scenario's input. */
  changes?: RunChange[];
};

export type EditableField = {
  path: string;
  format: "eur" | "percent" | "days" | "text" | "months" | string;
  label_en: string;
  label_fi: string;
  value: unknown;
};

export type RunChange = {
  path: string;
  label: { en: string; fi: string };
  /** eur, percent, days, text, months, or factor (money scaled to a new size). */
  format?: string;
  from: unknown;
  to: unknown;
};

/** Changes keyed by ``EditableField.path``; empty values mean "keep". */
export type ScenarioOverrides = Record<string, string | number>;

export async function getScenarioOutcome(slug: string) {
  return request<ScenarioOutcome>(`/api/scenarios/${encodeURIComponent(slug)}/outcome`);
}

/** How the scenario would behave with the given seed and changes (nothing is saved). */
export async function previewScenarioOutcome(
  slug: string,
  body: { seed: number; overrides: ScenarioOverrides; scale_money_to_size: boolean },
) {
  return request<ScenarioOutcome>(`/api/scenarios/${encodeURIComponent(slug)}/outcome`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export type RunListQuery = {
  scenario?: string;
  status?: string;
  model?: string;
  source?: string;
  seed?: number;
  date_from?: string;
  date_to?: string;
  q?: string;
  limit?: number;
  offset?: number;
};

export type RunList = {
  items: Run[];
  total: number;
  limit: number;
  offset: number;
  models: string[];
};

export async function listRuns(query: RunListQuery = {}) {
  const params = new URLSearchParams();
  const entries: [string, string | number | undefined][] = [
    ["scenario", query.scenario],
    ["status", query.status],
    ["model", query.model],
    ["source", query.source],
    ["seed", query.seed],
    ["date_from", query.date_from],
    ["date_to", query.date_to],
    ["q", query.q],
    ["limit", query.limit ?? 50],
    ["offset", query.offset ?? 0],
  ];
  for (const [key, value] of entries) {
    if (value === undefined || value === "") continue;
    params.set(key, String(value));
  }
  return request<RunList>(`/api/runs?${params.toString()}`);
}

export async function getRun(id: number) {
  return request<Run>(`/api/runs/${id}`);
}

export async function deleteRun(id: number) {
  return request<{ deleted: boolean }>(`/api/runs/${id}`, { method: "DELETE" });
}

/** Generate → Advanced: amount and format of the data. Left out = the defaults. */
export type OutputOptions = {
  invoice_count?: number | null;
  history_weeks?: number;
  projection_weeks?: number;
  accounting_entries?: boolean;
  excel?: boolean;
  csv?: boolean;
  number_style?: "fi" | "en";
  date_style?: "iso" | "fi" | "en";
};

/** One check of a run, in plain words (validation pass/fail list). */
export type CheckRow = {
  rule_id: string;
  title_en: string;
  title_fi: string;
  status: "pass" | "warning" | "fail" | "skipped";
};

export async function generatePreset(
  scenario_slug: string,
  opts?: {
    seed?: number;
    language?: "fi" | "en";
    compare?: boolean;
    judge?: boolean | null;
    compare_models?: string[];
    background?: boolean;
    overrides?: ScenarioOverrides;
    scale_money_to_size?: boolean;
    output?: OutputOptions;
  },
) {
  return request<Run>("/api/generate/preset", {
    method: "POST",
    body: JSON.stringify({
      scenario_slug,
      seed: opts?.seed ?? 42,
      write_xlsx: true,
      language: opts?.language ?? "fi",
      compare: opts?.compare ?? true,
      compare_models: opts?.compare_models,
      judge: opts?.judge ?? null,
      background: opts?.background ?? true,
      overrides: opts?.overrides,
      scale_money_to_size: opts?.scale_money_to_size ?? false,
      output: opts?.output,
    }),
  });
}

export async function generateFromText(body: {
  text: string;
  llm: "ollama";
  ollama_model: string;
  language: "fi" | "en";
  industry: string;
  company_size: string;
  months: number;
  seed: number;
  compare?: boolean;
  judge?: boolean | null;
  compare_models?: string[];
  background?: boolean;
  output?: OutputOptions;
}) {
  return request<Run>("/api/generate/from-text", {
    method: "POST",
    body: JSON.stringify({ ...body, write_xlsx: true, background: body.background ?? true }),
  });
}

export type OllamaModel = {
  name: string;
  size?: number | null;
  modified_at?: string | null;
  digest?: string | null;
  parameter_size?: string | null;
  family?: string | null;
};

export type OllamaModelsResponse = {
  available: boolean;
  host: string;
  models: OllamaModel[];
  error: string | null;
  recommended: string[];
  compare_shortlist?: string[];
  default_model?: string | null;
};

export async function listLlmModels() {
  return request<OllamaModelsResponse>("/api/llm/models");
}

export type ChatPreset = { id: string; question: string };

export type ChatResponse = {
  question: string;
  answer: string;
  figures: Record<string, unknown>;
  preset: string | null;
  llm_adapter: string;
  llm_model: string | null;
  model_source?: string | null;
  recommended_model?: string | null;
  model_override?: boolean;
  fallback_note: string | null;
  metrics: Record<string, unknown> | null;
};

export async function listChatPresets(language: "fi" | "en" = "fi") {
  return request<ChatPreset[]>(`/api/chat/presets?language=${language}`);
}

export async function listChatSuggestions(
  runId: number,
  body: {
    language: "fi" | "en";
    prior_questions?: string[];
    limit?: number;
  },
) {
  return request<ChatPreset[]>(`/api/runs/${runId}/chat/suggestions`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export type ChatLogEntry = {
  id: string;
  at: string;
  question: string;
  preset?: string | null;
  language?: string;
  status: "answered" | "withheld" | "failed";
  answer: string | null;
  /** Model text that failed the checks; for review only, never an answer. */
  withheld_draft?: string | null;
  reason: string | null;
  llm_adapter?: string | null;
  llm_model?: string | null;
  model_source?: string | null;
  model_override?: boolean | null;
  fallback_note?: string | null;
  figures?: Record<string, unknown>;
};

/** Every question asked of the virtual accountant on this run, oldest first. */
export async function getChatHistory(runId: number) {
  const res = await request<{ items: ChatLogEntry[] }>(`/api/runs/${runId}/chat/history`);
  return res.items;
}

export async function clearChatHistory(runId: number) {
  return request<{ ok: boolean }>(`/api/runs/${runId}/chat/history`, { method: "DELETE" });
}

export async function chatOnRun(
  runId: number,
  body: {
    question?: string;
    preset?: "cash_drop" | "cash_negative";
    language: "fi" | "en";
    llm?: "ollama";
    ollama_model?: string;
  },
) {
  return request<ChatResponse>(`/api/runs/${runId}/chat`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}


export type ScorecardModel = {
  model: string;
  status: string | null;
  composite: number | null;
  latency_ms: number | null;
  parameter_score: number | null;
  reading_score: number | null;
  mom_score: number | null;
  interpretation_score: number | null;
  judge_score: number | null;
  resource_use: string | number | Record<string, unknown> | null;
  spot_check_status: string | null;
  agreement: number | null;
  exclusion_reason: string | null;
  judge_cap_count?: number;
  failed_judge_count?: number;
  flagged_answer_count?: number;
  tokens_in?: number | null;
  tokens_out?: number | null;
  tokens_total?: number | null;
  runs?: number | null;
  cost?: ModelCost | null;
  language_markers?: string[];
};

/** Cost of one run (one full check of a scenario) on the user's own machine. */
export type ModelCost = {
  cost_per_run_eur: number | null;
  cost_per_1k_tokens_eur: number | null;
  cost_per_quality_eur: number | null;
  licence_eur_per_year: number;
  paid_licence: boolean;
  breakdown: {
    hardware_eur: number | null;
    upkeep_eur: number | null;
    licence_eur: number | null;
    electricity_eur: number | null;
  };
};

export type CostSettings = {
  hardware_price_eur: number;
  hardware_years: number;
  power_watts: number;
  electricity_eur_per_kwh: number;
  upkeep_hours_per_year: number;
  upkeep_eur_per_hour: number;
  runs_per_year: number;
  licence_eur_per_year: Record<string, number>;
};

export type ScorecardBoard = {
  judge: {
    name: string;
    wire_model: string;
    provider: string;
    live: boolean;
    label?: string | null;
  };
  judge_toggle: {
    enabled: boolean;
    updated_by: string | null;
    updated_at: string | null;
    resets_on_restart: boolean;
    armed_by_shell: boolean;
  };
  agreement_threshold: number;
  top_limit: number;
  top_count: number;
  top: ScorecardModel[];
  why: { en: string; fi: string };
  others: ScorecardModel[];
  provisional?: ScorecardModel[];
  recommendation_ready?: boolean;
  cost_fields_note?: string;
  cost_settings?: CostSettings;
  fingpt_warning?: string | null;
  fingpt_warning_fi?: string | null;
  race: {
    model: string;
    included: boolean;
    optional: boolean;
    availability: string;
    message: string | null;
    message_fi?: string | null;
  }[];
  fingpt: {
    model: string;
    included: boolean;
    optional: boolean;
    availability: string;
    message: string | null;
    message_fi?: string | null;
  };
  store_error: string | null;
  race_job?: RaceJob;
  ranking_advisory?: boolean;
  by_scenario?: { scenario_id: string; model: string; composite: number | null; latency_ms: number | null }[];
  judge_catalog?: { name: string; label: string; wire_model: string }[];
  judge_prompt?: string;
  judge_prompt_custom?: boolean;
  include_preferences?: boolean;
  preferences?: { text: string }[];
  review_status?: "not_started" | "in_progress" | "complete" | string;
};

export type RaceJob = {
  status: string;
  percent: number;
  stage: string;
  label_en: string;
  label_fi: string;
  models_total: number;
  models_done: number;
  current_model: string | null;
  started_by: string | null;
  started_at: string | null;
  finished_at: string | null;
  error: string | null;
  judge_enabled: boolean;
  include_optional: boolean;
  depth?: string;
  judge_note: string | null;
  models: { model: string; state: string }[];
};

export async function getScorecards() {
  return request<ScorecardBoard>("/api/scorecards");
}

export async function probeFingpt() {
  return request<ScorecardBoard>("/api/scorecards/fingpt-probe", { method: "POST" });
}

export type LineupEntry = {
  slot: string;
  slot_label_en: string;
  slot_label_fi: string;
  model: string;
  parameters_billion: number | null;
  score: number | null;
  reason_en: string;
  reason_fi: string;
};

export async function getLineup() {
  return request<{ lineup: LineupEntry[]; judge: string; server_reachable: boolean }>(
    "/api/scorecards/lineup",
  );
}

export async function saveCostSettings(body: Partial<CostSettings>) {
  return request<ScorecardBoard>("/api/scorecards/cost-settings", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function getRace() {
  return request<RaceJob>("/api/scorecards/race");
}

export type InstalledModels = {
  server_reachable: boolean;
  models: {
    model: string;
    group: string;
    group_label_en: string;
    group_label_fi: string;
    parameters_billion: number | null;
    disk_gb: number | null;
  }[];
  groups: { group: string; label_en: string; label_fi: string }[];
};

export async function getInstalledModels() {
  return request<InstalledModels>("/api/scorecards/installed-models");
}

export async function startRace(body: {
  include_optional?: boolean;
  models?: string[];
  depth?: "quick" | "full";
  languages?: "scenario" | "both";
  reference?: boolean;
}) {
  return request<RaceJob>("/api/scorecards/race", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export type JudgeStatus = { switch_on: boolean; key_set: boolean };

export async function getJudgeStatus() {
  return request<JudgeStatus>("/api/scorecards/judge-status");
}

export async function setLiveJudging(enabled: boolean) {
  return request<ScorecardBoard["judge_toggle"]>("/api/scorecards/judge", {
    method: "POST",
    body: JSON.stringify({ enabled }),
  });
}

export type JudgeConfig = {
  wire_model: string;
  name: string;
  label: string;
  prompt: string;
  prompt_custom: boolean;
  include_preferences: boolean;
  catalog: { name: string; label: string; wire_model: string }[];
};

export async function saveJudgeConfig(body: {
  wire_model?: string;
  prompt?: string | null;
  reset_prompt?: boolean;
  include_preferences?: boolean;
}) {
  return request<JudgeConfig>("/api/scorecards/judge-config", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export type SpotcheckVerdict = "agree" | "disagree" | "unsure";

export type SpotcheckDecision = {
  choice: "withhold" | "change_judge" | string;
  reviewer: string;
  date: string;
  model: string;
};

export type SpotcheckFigure = {
  label_en: string;
  label_fi: string;
  value: number | null;
};

export type SpotcheckFailure = {
  row_id: string;
  model: string;
  scenario_id: string;
  reason: string;
  marker?: string | null;
};

export type SpotcheckRow = {
  row_id: string;
  set: "fixed" | "random" | string;
  review_list?: "interpretation" | "factual" | string;
  model: string;
  scenario_id: string;
  seed: number;
  question_id: string;
  question: string;
  model_answer: string;
  verdict?: SpotcheckVerdict | null;
  note?: string | null;
  judge_verdict?: string | null;
  judge_score?: number | null;
  auto_score?: number | null;
  judge_note?: string | null;
  field_names?: string[];
  figures?: SpotcheckFigure[];
  figures_missing?: boolean;
};

export type SpotcheckModel = {
  model: string;
  status: string;
  agreement?: number | null;
  decision_pending: boolean;
  decision?: SpotcheckDecision | null;
  interpretation_reviews?: number;
};

export type SpotcheckAudit = {
  reviewer: string;
  date: string;
  row_id: string;
  verdict: string;
};

export type SpotcheckSheet = {
  submitted: boolean;
  reviewer?: string | null;
  submitted_at?: string | null;
  random_seed: number;
  fixed_seeds: number[];
  random_per_model: number;
  agreement_threshold: number;
  min_interpretation_reviews?: number;
  empty_count?: number;
  automatic_failures?: SpotcheckFailure[];
  ready_made_scenarios: string[];
  judge: ScorecardBoard["judge"];
  judge_toggle: ScorecardBoard["judge_toggle"];
  rows: SpotcheckRow[];
  models: SpotcheckModel[];
  audit: SpotcheckAudit[];
  decisions: SpotcheckDecision[];
  ranking_advisory?: boolean;
  review_status?: string;
  judge_catalog?: ScorecardBoard["judge_catalog"];
  judge_prompt?: string;
  judge_prompt_custom?: boolean;
  include_preferences?: boolean;
  preferences?: { text: string }[];
};

export async function getSpotcheck() {
  return request<SpotcheckSheet>("/api/spotcheck");
}

export async function submitSpotcheck(body: {
  reviewer: string;
  verdicts: { row_id: string; verdict: SpotcheckVerdict; note?: string }[];
}) {
  return request<SpotcheckSheet>("/api/spotcheck", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function decideSpotcheck(body: {
  reviewer: string;
  model: string;
  choice: "withhold" | "change_judge";
}) {
  return request<SpotcheckSheet>("/api/spotcheck/decisions", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function artifactUrl(runId: number, filename: string) {
  return `${API_BASE}/api/runs/${runId}/artifacts/${encodeURIComponent(filename)}`;
}

export type WorkbookSheet = { name: string; rows: number; columns: number; header: string[] };

/** Tabs of a run's Excel file: name, data rows, columns and header row. */
export async function getArtifactSheets(runId: number, filename: string) {
  return request<{ filename: string; sheets: WorkbookSheet[] }>(
    `/api/runs/${runId}/artifacts/${encodeURIComponent(filename)}/sheets`,
  );
}

export async function fetchArtifactText(runId: number, filename: string) {
  const res = await fetch(artifactUrl(runId, filename), { headers: authHeaders() });
  if (!res.ok) throw new Error("Failed to load artifact");
  return res.text();
}

export async function downloadArtifact(runId: number, filename: string) {
  const res = await fetch(artifactUrl(runId, filename), { headers: authHeaders() });
  if (!res.ok) throw new Error("Download failed");
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

// ---------------------------------------------------------------- research

export type Rating = "yes" | "partly" | "no";

export type AnswerCard = {
  id: string;
  model: string;
  scenario_id: string;
  seed: number;
  language: string;
  question: string | null;
  answer: string | null;
  withheld: boolean;
  reviewed: boolean;
  review?: { ratings: Record<string, Rating>; note: string; reviewer: string; at: string };
  judge_score?: number | null;
  judge_notes?: string | null;
  code_score?: number | null;
  score_rationale?: string | null;
};

export type DataCard = {
  id: string;
  source: string;
  kind: "month" | "invoices" | "projection" | "history";
  context: {
    description_en: string;
    description_fi: string;
    industry: string;
    company_size: string;
  };
  content: unknown;
  review?: { verdict: string; note: string; reviewer: string; at: string } | null;
};

export type ReviewSummary = {
  answers_reviewed: number;
  agreement_with_judge: number | null;
  agreement_pairs: number;
  models: {
    model: string;
    reviewed: number;
    human_score: number | null;
    agreement_with_judge: number | null;
  }[];
  data_reviewed: number;
  data_credible_share: number | null;
  data_by_kind: Record<string, Record<string, number>>;
  data_notes: { id: string; verdict: string; note: string }[];
};

export type ReviewPayload = {
  answers: AnswerCard[];
  data: DataCard[];
  summary: ReviewSummary;
  benchmark_finished_at: string | null;
};

export async function getReview() {
  return request<ReviewPayload>("/api/review");
}

export async function reviewAnswer(body: {
  id: string;
  ratings: Record<string, Rating>;
  note: string;
}) {
  return request<ReviewPayload>("/api/review/answer", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function reviewData(body: { id: string; verdict: string; note: string }) {
  return request<ReviewPayload>("/api/review/data", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export type ReportModel = {
  model: string;
  group: string;
  group_label_en: string;
  group_label_fi: string;
  finished: boolean;
  reason: string | null;
  reason_fi?: string | null;
  answered_sets?: number | null;
  asked_sets?: number | null;
  place?: number;
  overall: number | null;
  parameters: number | null;
  reading: number | null;
  changes: number | null;
  interpretation: number | null;
  judge: number | null;
  finnish: number | null;
  overall_fi?: number | null;
  overall_en?: number | null;
  latency_ms: number | null;
  tokens_per_answer_set: number | null;
  memory_gb: number | null;
  withheld_answers: number | null;
  answer_sets: number | null;
  cost_per_run_eur: number | null;
  cost_per_quality_eur: number | null;
  human_score: number | null;
  human_reviewed: number;
  agreement_with_judge: number | null;
};

export type ReportReference = {
  model: string | null;
  available: boolean;
  reason?: string | null;
  reason_fi?: string | null;
  complete?: boolean;
  overall?: number | null;
  parameters?: number | null;
  reading?: number | null;
  changes?: number | null;
  interpretation?: number | null;
  finnish?: number | null;
  overall_fi?: number | null;
  overall_en?: number | null;
  latency_ms?: number | null;
  tokens_per_answer_set?: number | null;
  answer_sets?: number | null;
  cost_eur?: number | null;
};

export type Report = {
  reference?: ReportReference | null;
  title_en: string;
  title_fi: string;
  disclaimer_en: string;
  disclaimer_fi: string;
  has_results: boolean;
  finished_at: string | null;
  depth: string | null;
  seeds: number[] | null;
  scenarios: string[] | null;
  languages?: "scenario" | "both";
  judge: string | null;
  judge_used: boolean;
  hardware: MachineDetails | null;
  method_en: string[];
  method_fi: string[];
  weights: Record<string, number>;
  models: ReportModel[];
  findings: {
    best_overall: string | null;
    best_in_group: Record<string, { model: string; overall: number | null }>;
    fastest: { model: string; value: number } | null;
    best_value: { model: string; value: number } | null;
    best_finnish: { model: string; value: number } | null;
    best_interpretation: { model: string; value: number } | null;
    best_parameters: { model: string; value: number } | null;
  };
  by_scenario: { scenario_id: string; model: string; composite: number | null }[];
  judge_notes: { scenario_id: string; seed: number; ranking: string[]; reason: string }[];
  spot_checks: ReviewSummary;
  cost_settings: Record<string, unknown>;
  limitations_en: string[];
  limitations_fi: string[];
};

export async function getReport() {
  return request<Report>("/api/report");
}
