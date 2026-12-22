import { ApiOutlined, FundOutlined, InboxOutlined, SwapOutlined } from "@ant-design/icons";
import type { ReactNode } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";

import { PeriodFilter } from "../components/PeriodFilter";
import { usePeriod } from "../state/period";

const SECTIONS: { path: string; label: string; icon: ReactNode }[] = [
  { path: "/", label: "Обзор", icon: <FundOutlined /> },
  { path: "/operations", label: "Операции", icon: <SwapOutlined /> },
  { path: "/stock", label: "Остатки", icon: <InboxOutlined /> },
  { path: "/integrations", label: "Интеграции", icon: <ApiOutlined /> },
];
// Журнал интеграций от периода не зависит — фильтр там скрыт, чтобы не вводить в заблуждение.
const WITHOUT_PERIOD = ["/integrations"];

function Links() {
  const { search } = usePeriod();
  return (
    <>
      {SECTIONS.map((section) => (
        <NavLink key={section.path} to={{ pathname: section.path, search }} end={section.path === "/"}>
          {section.icon}
          <span>{section.label}</span>
        </NavLink>
      ))}
    </>
  );
}

export function AppLayout() {
  const { search } = usePeriod();
  const { pathname } = useLocation();
  return (
    <div className="shell">
      <header className="topbar">
        <div className="topbar-inner">
          <Link className="brand" to={{ pathname: "/", search }}>
            <img src="/favicon.svg" alt="" />
            Управленческая аналитика
            <small>прототип</small>
          </Link>
          <nav className="nav" aria-label="Разделы">
            <Links />
          </nav>
        </div>
        {!WITHOUT_PERIOD.includes(pathname) && <PeriodFilter />}
      </header>
      <main className="content">
        <Outlet />
      </main>
      <nav className="tabbar" aria-label="Разделы">
        <Links />
      </nav>
    </div>
  );
}
