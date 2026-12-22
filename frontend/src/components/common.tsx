import { Alert, Button, Skeleton } from "antd";
import type { ReactNode } from "react";

import { errorText } from "../api/client";
import { marginText, money } from "../lib/format";

/** Число, по нажатию на которое открывается расшифровка. */
export function NumButton({
  value,
  onClick,
  label,
  className,
}: {
  value: number;
  onClick: () => void;
  label: string;
  className?: string;
}) {
  return (
    <button
      type="button"
      className={`num-link ${className ?? ""}`}
      aria-label={`${label}: ${money(value)}. Показать операции`}
      onClick={(event) => {
        event.stopPropagation();
        onClick();
      }}
    >
      {money(value)}
    </button>
  );
}

export function signClass(value: number): string {
  return value > 0 ? "positive" : value < 0 ? "negative" : "";
}

export function Margin({ value }: { value: number | null }) {
  return <span className={`num ${value !== null && value < 0 ? "negative" : ""}`}>{marginText(value)}</span>;
}

export function MarketplaceTag({ name }: { name: string }) {
  return <span className="mp-tag">{name}</span>;
}

export function LoadError({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  return (
    <Alert
      type="error"
      showIcon
      title="Не удалось загрузить данные"
      description={errorText(error)}
      action={<Button onClick={onRetry}>Повторить</Button>}
    />
  );
}

export function Loading({ rows = 4 }: { rows?: number }) {
  return <Skeleton active title={false} paragraph={{ rows }} />;
}

export function Panel({
  title,
  aside,
  flush,
  children,
}: {
  title: string;
  aside?: ReactNode;
  flush?: boolean;
  children: ReactNode;
}) {
  return (
    <section className={`panel ${flush ? "panel-flush" : ""}`}>
      <div className="panel-head">
        <h2>{title}</h2>
        {aside}
      </div>
      {children}
    </section>
  );
}

const SOURCE_LABELS: Record<string, string> = {
  manual: "введено вручную",
  seed: "начальные данные",
  ozon: "из API Ozon",
  wb: "из API Wildberries",
};

export function sourceLabel(source: string): string {
  return SOURCE_LABELS[source] ?? source;
}
