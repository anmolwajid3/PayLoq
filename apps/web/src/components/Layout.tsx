import { NavLink, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../auth";
import {
  IconCompany,
  IconGenerate,
  IconRuns,
  IconScenarios,
  IconScorecards,
} from "./icons";
import { t } from "../i18n";

export function Layout() {
  const { username, lang, setLang, logout } = useAuth();
  const { pathname } = useLocation();
  const inStudy = ["/scorecards", "/spotcheck", "/report"].some((path) => pathname.startsWith(path));

  return (
    <div className="app-shell">
      <header className="topbar">
        <NavLink to="/" className="brand">
          Liquidity <em>Lab</em>
        </NavLink>
        <nav className="nav">
          <NavLink to="/scenarios" className={({ isActive }) => (isActive ? "active" : "")}>
            <IconScenarios />
            {t("scenarios", lang)}
          </NavLink>
          <NavLink to="/generate" className={({ isActive }) => (isActive ? "active" : "")}>
            <IconGenerate />
            {t("generate", lang)}
          </NavLink>
          <NavLink to="/company-data" className={({ isActive }) => (isActive ? "active" : "")}>
            <IconCompany />
            {t("companyData", lang)}
          </NavLink>
          <NavLink to="/runs" className={({ isActive }) => (isActive ? "active" : "")}>
            <IconRuns />
            {t("runs", lang)}
          </NavLink>
          <NavLink to="/scorecards" className={inStudy ? "active" : ""}>
            <IconScorecards />
            {t("studyTitle", lang)}
          </NavLink>
          <div className="lang-toggle" aria-label="Language">
            <button
              type="button"
              className={lang === "fi" ? "active" : ""}
              onClick={() => setLang("fi")}
            >
              FI
            </button>
            <button
              type="button"
              className={lang === "en" ? "active" : ""}
              onClick={() => setLang("en")}
            >
              EN
            </button>
          </div>
          {username && (
            <button type="button" className="btn btn-ghost" onClick={logout}>
              {t("logout", lang)}
            </button>
          )}
        </nav>
      </header>
      <main className="main">
        <Outlet />
      </main>
    </div>
  );
}
