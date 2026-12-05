import { jsPDF } from "jspdf";
import autoTable from "jspdf-autotable";
import type { Report } from "../api";
import type { Lang } from "../i18n";
import { t } from "../i18n";
import {
  findingLines,
  modelCells,
  modelColumns,
  referenceCells,
  spotCheckLines,
} from "./reportText";

type Doc = jsPDF & { lastAutoTable?: { finalY: number } };

const MARGIN = 14;

/** The results report as a PDF: the same content as the Report page. */
export function exportReportPdf(report: Report, lang: Lang): void {
  const doc = new jsPDF({ orientation: "landscape", unit: "mm", format: "a4" }) as Doc;
  const width = doc.internal.pageSize.getWidth() - 2 * MARGIN;
  const height = doc.internal.pageSize.getHeight();
  let y = MARGIN;

  const ensure = (needed: number) => {
    if (y + needed > height - MARGIN) {
      doc.addPage();
      y = MARGIN;
    }
  };
  const title = (text: string) => {
    ensure(12);
    doc.setFont("helvetica", "bold");
    doc.setFontSize(12);
    doc.text(text, MARGIN, y + 5);
    y += 9;
  };
  const para = (text: string, size = 9) => {
    doc.setFont("helvetica", "normal");
    doc.setFontSize(size);
    for (const line of doc.splitTextToSize(text, width) as string[]) {
      ensure(5);
      doc.text(line, MARGIN, y + 4);
      y += size * 0.45;
    }
    y += 1.5;
  };
  const table = (head: string[], body: string[][]) => {
    autoTable(doc, {
      startY: y,
      head: [head],
      body,
      margin: { left: MARGIN, right: MARGIN },
      styles: { fontSize: 7.5, cellPadding: 1.2 },
      headStyles: { fillColor: [18, 63, 60] },
    });
    y = (doc.lastAutoTable?.finalY ?? y) + 6;
  };

  doc.setFont("helvetica", "bold");
  doc.setFontSize(16);
  doc.text(lang === "fi" ? report.title_fi : report.title_en, MARGIN, y + 6);
  y += 12;
  para(lang === "fi" ? report.disclaimer_fi : report.disclaimer_en, 8.5);
  if (report.finished_at) para(`${t("reportFinishedAt", lang)}: ${report.finished_at}`, 8.5);
  if (!report.has_results) {
    para(t("benchReportEmpty", lang));
  } else {
    title(t("reportFindings", lang));
    findingLines(report, lang).forEach((line) => para(`• ${line}`));
    title(t("reportModels", lang));
    table(
      modelColumns(lang),
      [
        ...report.models.map((m) => modelCells(m, lang)),
        ...(report.reference ? [referenceCells(report.reference, lang)] : []),
      ],
    );
    if (report.reference) para(t("reportRefNote", lang), 8);
    if (report.by_scenario.length) {
      title(t("reportByScenario", lang));
      table(
        [t("reviewScenario", lang), t("filterModel", lang), t("reportOverall", lang)],
        report.by_scenario.map((row) => [
          row.scenario_id,
          row.model,
          row.composite == null ? "—" : row.composite.toFixed(2),
        ]),
      );
    }
    title(t("reportSpotChecks", lang));
    spotCheckLines(report, lang).forEach((line) => para(line));
    if (report.hardware) {
      title(t("machineTitle", lang));
      const hw = report.hardware;
      para(
        [
          hw.note,
          [hw.processor, hw.architecture].filter(Boolean).join(" · "),
          hw.cpu_cores != null ? `${hw.cpu_cores} ${t("machineCores", lang)}` : null,
          hw.memory_gb_visible != null ? `${hw.memory_gb_visible} GB` : null,
          [hw.model_server, hw.model_server_version].filter(Boolean).join(" "),
        ]
          .filter(Boolean)
          .join(" · "),
      );
    }
  }
  title(t("reportMethod", lang));
  (lang === "fi" ? report.method_fi : report.method_en).forEach((line) => para(`• ${line}`));
  title(t("reportLimitations", lang));
  (lang === "fi" ? report.limitations_fi : report.limitations_en).forEach((line) =>
    para(`• ${line}`),
  );
  doc.save(`payloq-report-${(report.finished_at || "empty").slice(0, 10)}.pdf`);
}
