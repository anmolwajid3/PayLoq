/** Adapter and model text for run headers. The name "none" is never shown. */

function clean(value: string | null | undefined): string {
  const text = (value ?? "").trim();
  if (!text || text.toLowerCase() === "none" || text.toLowerCase() === "null") return "";
  return text;
}

export function formatLlmLabel(
  adapter: string | null | undefined,
  model: string | null | undefined,
): string {
  const adapterName = clean(adapter);
  const modelName = clean(model);
  if (adapterName && modelName) return `${adapterName} · ${modelName}`;
  return adapterName || modelName;
}
