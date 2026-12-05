import type { MachineDetails as Machine } from "../api";
import { t } from "../i18n";

/** The machine a comparison ran on, as far as the software can see it. */
export function MachineDetails({ machine, lang }: { machine?: Machine | null; lang: "fi" | "en" }) {
  if (!machine) return null;
  const gpu =
    machine.gpu_used == null
      ? "—"
      : machine.gpu_used
        ? t("machineGpuUsed", lang)
        : t("machineGpuNotUsed", lang);
  const server = [machine.model_server, machine.model_server_version].filter(Boolean).join(" ");
  const rows: [string, string][] = [
    [t("machineNote", lang), machine.note || "—"],
    [
      t("machineProcessor", lang),
      [machine.processor, machine.architecture].filter(Boolean).join(" · ") || "—",
    ],
    [t("machineCores", lang), machine.cpu_cores != null ? String(machine.cpu_cores) : "—"],
    [
      t("machineMemory", lang),
      machine.memory_gb_visible != null ? `${machine.memory_gb_visible} GB` : "—",
    ],
    [t("machineGpu", lang), gpu],
    [t("machineServer", lang), server || "—"],
  ];
  return (
    <div className="machine-details">
      <strong>{t("machineTitle", lang)}</strong>
      <dl>
        {rows.map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
