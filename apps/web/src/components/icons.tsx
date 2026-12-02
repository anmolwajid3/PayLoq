import type { ReactNode } from "react";

type IconProps = { className?: string };

function Svg({ className, children }: IconProps & { children: ReactNode }) {
  return (
    <svg className={className ? `icon ${className}` : "icon"} viewBox="0 0 24 24" aria-hidden="true">
      {children}
    </svg>
  );
}

const stroke = {
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.8,
  strokeLinecap: "round" as const,
  strokeLinejoin: "round" as const,
};

export function IconScenarios() {
  return (
    <Svg>
      <path {...stroke} d="M4 6h16M4 12h16M4 18h10" />
    </Svg>
  );
}

export function IconGenerate() {
  return (
    <Svg>
      <path {...stroke} d="M12 5v14M5 12h14" />
    </Svg>
  );
}

export function IconCompany() {
  return (
    <Svg>
      <path {...stroke} d="M4 20V9l8-5 8 5v11" />
      <path {...stroke} d="M9 20v-6h6v6" />
    </Svg>
  );
}

export function IconRuns() {
  return (
    <Svg>
      <circle {...stroke} cx="12" cy="12" r="8" />
      <path {...stroke} d="M12 8v5l3 2" />
    </Svg>
  );
}

export function IconScorecards() {
  return (
    <Svg>
      <path {...stroke} d="M5 19V10M12 19V5M19 19v-7" />
    </Svg>
  );
}

export function IconSpotcheck() {
  return (
    <Svg>
      <path {...stroke} d="M8 12l3 3 5-6" />
      <circle {...stroke} cx="12" cy="12" r="8" />
    </Svg>
  );
}

export function IconOpen() {
  return (
    <Svg>
      <path {...stroke} d="M8 6H5v13h13v-3" />
      <path {...stroke} d="M10 14L19 5M14 5h5v5" />
    </Svg>
  );
}

export function IconDataset() {
  return (
    <Svg>
      <path {...stroke} d="M5 7c0-1.5 3-3 7-3s7 1.5 7 3-3 3-7 3-7-1.5-7-3z" />
      <path {...stroke} d="M5 7v5c0 1.5 3 3 7 3s7-1.5 7-3V7" />
      <path {...stroke} d="M5 12v5c0 1.5 3 3 7 3s7-1.5 7-3v-5" />
    </Svg>
  );
}

export function IconRefresh() {
  return (
    <Svg>
      <path {...stroke} d="M20 12a8 8 0 1 1-2.2-5.5" />
      <path {...stroke} d="M20 5v5h-5" />
    </Svg>
  );
}

export function IconPdf() {
  return (
    <Svg>
      <path {...stroke} d="M7 3h7l5 5v13H7z" />
      <path {...stroke} d="M14 3v5h5" />
    </Svg>
  );
}

export function IconTrash() {
  return (
    <Svg>
      <path {...stroke} d="M5 7h14M9 7V5h6v2M8 7l1 13h6l1-13" />
    </Svg>
  );
}

export function IconAsk() {
  return (
    <Svg>
      <path {...stroke} d="M6 18l-2 3V6h16v12z" />
    </Svg>
  );
}

export function IconStatus({ status }: { status: string }) {
  const ok = status === "ok" || status === "ranked" || status === "done";
  const bad = status === "error" || status === "failed" || status === "timed_out" || status === "unavailable";
  return (
    <span className={ok ? "status-dot ok" : bad ? "status-dot bad" : "status-dot"} aria-hidden="true" />
  );
}
