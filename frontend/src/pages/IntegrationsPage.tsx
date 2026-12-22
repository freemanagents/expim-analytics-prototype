import { ReloadOutlined, SyncOutlined } from "@ant-design/icons";
import { Alert, App, Button, Empty, Popconfirm, Select, Table } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useState } from "react";

import { errorText } from "../api/client";
import { useMeta, useResetDemo, useRunSync, useSyncJournal } from "../api/hooks";
import type { SyncError, SyncRun } from "../api/types";
import { LoadError, Loading, Panel } from "../components/common";
import { localDateTime } from "../lib/format";
import { useIsMobile } from "../lib/useIsMobile";

const SCENARIO_LABELS: Record<string, string> = {
  base: "Текущая выгрузка",
  correction: "Корректировка задним числом",
};

const SOURCE_NAMES: Record<string, string> = { ozon: "Ozon", wb: "Wildberries" };

const EVENT_LABELS: Record<SyncError["event_type"], string> = {
  sale: "продажа",
  return: "возврат",
  finance: "финансовая операция",
};

const scenarioLabel = (code: string) => SCENARIO_LABELS[code] ?? code;

function summary(run: SyncRun): string {
  const parts = [`получено ${run.fetched}`, `новых ${run.inserted}`, `изменено ${run.updated}`, `без изменений ${run.unchanged}`];
  if (run.failed > 0) parts.push(`не применено ${run.failed}`);
  return parts.join(", ");
}

function SyncCard({ source, note, scenarios }: { source: string; note: string; scenarios: string[] }) {
  const { message } = App.useApp();
  const sync = useRunSync();
  const [scenario, setScenario] = useState("base");
  const name = SOURCE_NAMES[source] ?? source;

  return (
    <Panel title={name}>
      <p className="muted">{note}</p>
      <div className="sync-controls">
        <Select
          data-testid={`scenario-${source}`}
          value={scenario}
          onChange={setScenario}
          aria-label={`Сценарий выгрузки ${name}`}
          options={scenarios.map((code) => ({ value: code, label: scenarioLabel(code) }))}
        />
        <Button
          type="primary"
          icon={<SyncOutlined />}
          loading={sync.isPending}
          onClick={() =>
            sync.mutate(
              { source, scenario },
              {
                onSuccess: (run) =>
                  run.failed > 0
                    ? message.warning(`${name}: часть записей не применена`)
                    : message.success(`${name}: синхронизация завершена`),
                onError: (error) => message.error(errorText(error), 6),
              },
            )
          }
        >
          Синхронизировать {name}
        </Button>
      </div>
      {sync.data && (
        <p className="sync-result" data-testid={`sync-result-${source}`}>
          Последний запуск: {summary(sync.data)}.
        </p>
      )}
    </Panel>
  );
}

const runColumns: ColumnsType<SyncRun> = [
  { title: "Время", render: (_, run) => <span className="num">{localDateTime(run.started_at)}</span> },
  { title: "Площадка", render: (_, run) => SOURCE_NAMES[run.source] ?? run.source },
  { title: "Сценарий", render: (_, run) => scenarioLabel(run.scenario) },
  { title: "Получено", align: "right", dataIndex: "fetched" },
  { title: "Новых", align: "right", dataIndex: "inserted" },
  { title: "Изменено", align: "right", dataIndex: "updated" },
  { title: "Без изменений", align: "right", dataIndex: "unchanged" },
  { title: "Не применено", align: "right", dataIndex: "failed" },
  {
    title: "Итог",
    render: (_, run) => (
      <span className={`status-dot ${run.status === "ok" ? "" : "warn"}`}>
        {run.status === "ok" ? "успешно" : run.status === "partial" ? "частично" : "выполняется"}
      </span>
    ),
  },
];

export function IntegrationsPage() {
  const { message } = App.useApp();
  const isMobile = useIsMobile();
  const { data: meta } = useMeta();
  const journal = useSyncJournal();
  const reset = useResetDemo();
  const scenarios = meta?.scenarios ?? ["base"];

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Интеграции</h1>
          <p>
            Продажи, возвраты и расходы приходят из API маркетплейсов. В прототипе API имитируется
            файлами в форматах Ozon и Wildberries; загрузка устроена так же, как будет с настоящими
            ключами.
          </p>
        </div>
        <Popconfirm
          title="Сбросить демо-данные?"
          description="Все добавленные операции удалятся, вернутся исходные данные из задания."
          okText="Сбросить"
          cancelText="Отмена"
          onConfirm={() =>
            reset.mutate(undefined, {
              onSuccess: () => message.success("Данные сброшены к исходным"),
              onError: (error) => message.error(errorText(error), 6),
            })
          }
        >
          <Button icon={<ReloadOutlined />} loading={reset.isPending}>
            Сбросить демо-данные
          </Button>
        </Popconfirm>
      </div>

      <div className="sync-grid">
        <SyncCard
          source="ozon"
          scenarios={scenarios}
          note="Отправления, начисления по ним и возвраты. Повторный запуск не создаёт дублей: записи сверяются по номеру отправления."
        />
        <SyncCard
          source="wb"
          scenarios={scenarios}
          note="Продажи, возвраты и детализация отчёта реализации. В сценарии «Корректировка» площадка задним числом меняет комиссию продажи от 06.12 со 150 на 180 ₽."
        />
      </div>

      <Panel title="Что проверить">
        <ol className="steps">
          <li>Запустите синхронизацию повторно — все записи попадут в «без изменений», показатели не изменятся.</li>
          <li>
            Выберите для Wildberries «Корректировка задним числом» — одна запись обновится, расходы вырастут
            до 1 320 ₽, прибыль снизится до 1 580 ₽.
          </li>
          <li>Верните «Текущую выгрузку» и синхронизируйте снова — показатели вернутся к исходным.</li>
        </ol>
      </Panel>

      <div style={{ height: 20 }} />

      {journal.isPending ? (
        <Loading />
      ) : journal.isError ? (
        <LoadError error={journal.error} onRetry={() => journal.refetch()} />
      ) : (
        <div className="stack">
          {journal.data.errors.length > 0 && (
            <Alert
              type="warning"
              showIcon
              title={`Не применено записей: ${journal.data.errors.length}`}
              description={
                <ul className="rows">
                  {journal.data.errors.map((item) => (
                    <li key={item.id}>
                      <span>
                        <b>
                          {SOURCE_NAMES[item.source] ?? item.source} · {EVENT_LABELS[item.event_type]}
                        </b>
                        <span className="sub">
                          {item.error} Запись {item.external_id} будет проверена при следующем запуске.
                        </span>
                      </span>
                    </li>
                  ))}
                </ul>
              }
            />
          )}
          <Panel title="Журнал запусков" flush={!isMobile}>
            {journal.data.runs.length === 0 ? (
              <Empty description="Запусков ещё не было" />
            ) : isMobile ? (
              <ul className="rows">
                {journal.data.runs.map((run) => (
                  <li key={run.id}>
                    <span>
                      <b>
                        {SOURCE_NAMES[run.source] ?? run.source} · {scenarioLabel(run.scenario)}
                      </b>
                      <span className="sub">
                        {localDateTime(run.started_at)} · {summary(run)}
                      </span>
                    </span>
                    <span className={`status-dot ${run.status === "ok" ? "" : "warn"}`}>
                      {run.status === "ok" ? "успешно" : "частично"}
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <Table
                rowKey="id"
                size="middle"
                columns={runColumns}
                dataSource={journal.data.runs}
                pagination={journal.data.runs.length > 20 ? { pageSize: 20, showSizeChanger: false } : false}
                scroll={{ x: 860 }}
              />
            )}
          </Panel>
        </div>
      )}
    </>
  );
}
