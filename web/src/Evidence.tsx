import { Activity, ShieldCheck } from "lucide-react";
import { label, stopText, type Lang } from "./text";
import type { Result } from "./types";

function fmtE(x: number) {
  return x >= 1e4
    ? x.toExponential(2)
    : x.toLocaleString("en", { maximumFractionDigits: 2 });
}

function Chart({ history, t }: { history: number[]; t: Lang }) {
  const height = (n: number) =>
    118 -
    105 *
      Math.min(
        1,
        Math.log10(Math.max(0, n) + 1) /
          Math.max(2.24, Math.log10(Math.max(101, ...history) + 1)),
      );
  const series = [1, ...history];
  const x = (i: number) => 30 + 96 * i;
  return (
    <div className="plot">
      <svg
        viewBox="0 0 540 150"
        role="img"
        aria-label={t("Evidence by closed batch", "Свидетельство по порциям")}
      >
        {Array.from({ length: 6 }, (_, i) => (
          <g key={i}>
            <path d={"M" + x(i) + " 12V119"} className="grid" />
            <text x={x(i)} y="140" textAnchor="middle">
              {i * 24}
            </text>
          </g>
        ))}
        <path d="M30 119H510" className="grid" />
        <path d={"M30 " + height(100) + "H510"} className="threshold" />
        <text
          x="510"
          y={height(100) - 5}
          textAnchor="end"
          className="threshold-text"
        >
          100
        </text>
        <polyline
          stroke="var(--blue)"
          strokeWidth={2.6}
          fill="none"
          points={series.map((e, i) => x(i) + "," + height(e)).join(" ")}
        />
        {series.map((e, i) => (
          <circle
            cx={x(i)}
            key={i}
            cy={height(e)}
            r={4.5}
            fill="var(--paper)"
            stroke="var(--blue)"
            strokeWidth="2.6"
          >
            <title>{fmtE(e)}</title>
          </circle>
        ))}
      </svg>
      <div className="axis">
        {t("Requests · both channels", "Запросы по обоим каналам")}
      </div>
    </div>
  );
}

export function Evidence({
  data,
  t,
  running,
}: {
  data: Result;
  t: Lang;
  running: boolean;
}) {
  const { decision: d, score, truth } = data;
  const verdict = d?.verdict;
  const title =
    verdict === "changed"
      ? t("Behavior changed", "Поведение изменилось")
      : verdict === "no_difference_detected"
        ? t("No difference detected", "Отличий не найдено")
        : d
          ? t("Insufficient data", "Данных не хватило")
          : running
            ? t("Checking both channels…", "Проверяем оба канала…")
            : t("Ready to compare", "Готово к сравнению");
  const signals = score?.signals ?? {};
  const obs = truth?.counts;
  const hits = Object.entries(signals)
    .sort((a, b) => b[1].contribution - a[1].contribution)
    .filter(([, v]) => v.e > 1);
  return (
    <div className="output">
      <section className="sheet evidence" aria-live="polite">
        <div className="cap">
          <span className="eyebrow">
            {running ? <Activity size={17} /> : <ShieldCheck size={17} />}
            {t("Blind decision", "Слепая оценка")}
          </span>
          <span className="mono">
            {data.rows.length} / 60 {t("pairs", "пар")}
          </span>
        </div>
        <h2>{title}</h2>
        <p className="muted">
          {d
            ? verdict === "changed"
              ? t("Strongest signal: ", "Ведущий сигнал: ") +
                label(hits[0]?.[0] ?? "combined", t)
              : verdict === "no_difference_detected"
                ? t(
                    "Small or rare changes can still go unnoticed.",
                    "Редкие и малые изменения можно пропустить.",
                  )
                : stopText(d.reason, t)
            : t(
                "The detector sees only paired observations.",
                "Детектор видит только оценки парных ответов.",
              )}
        </p>
        <div className="meter">
          <div>
            <b>{fmtE(score?.e ?? 1)}</b>
            <span> / 100</span>
          </div>
          <small>
            {t("Evidence · log scale", "Свидетельство · лог. шкала")}
          </small>
        </div>
        <Chart history={score?.history || []} t={t} />
        <p className="tiny">
          {t(
            "An alarm requires 100. Evidence can decrease between batches. The 1% risk target assumes symmetric controls.",
            "Тревога при 100. Показатель может уменьшаться. Цель в 1% предполагает симметричные каналы в контроле.",
          )}
        </p>
        {d && (
          <div className="bill">
            {d.calls.A + d.calls.B} {t("calls", "запросов")} ·{" "}
            {d.evidence_source === "offline"
              ? t("Synthetic · no charge", "Симуляция · бесплатно")
              : d.cost.total_usd === null
                ? t("At most $", "Не больше $") +
                  (
                    (d.cost.known_nano_usd + d.cost.held_nano_usd) /
                    1e9
                  ).toFixed(4)
                : "$" + d.cost.total_usd}{" "}
            {d.refund && t(" · Quota restored", " · Попытка возвращена")}
          </div>
        )}
      </section>
      {obs && truth && (
        <section className="sheet revealed">
          <div className="cap">
            <h3>{t("Blind test reveal", "Раскрытие сценария")}</h3>
            <b>{truth.scenario.percent}%</b>
          </div>
          <p>
            {obs.modified === 0
              ? t(
                  "No B requests were modified.",
                  "Ни один запрос B не изменился.",
                )
              : t("Modified requests", "Изменённые запросы") +
                " · " +
                obs.modified +
                " / " +
                obs.sent}
          </p>
          <div className="gridline">
            {truth.slots.map((v) => (
              <i
                key={v.slot}
                title={String(v.slot + 1)}
                className={v.modified ? "touched" : ""}
              />
            ))}
          </div>
          <small>
            {obs.selected} {t("selected", "выбрано")} · {obs.eligible}{" "}
            {t("eligible", "подходят")} · {obs.valid_pair}{" "}
            {t("complete pairs", "полных пар")}
          </small>
          <p>
            {obs.modified > 0 && verdict === "no_difference_detected"
              ? t(
                  "Missed intervention. Inspect the response pairs below.",
                  "Подмена пропущена. Откройте пары ниже для разбора.",
                )
              : obs.modified === 0 && verdict === "changed"
                ? t(
                    "Alarm with no injected change.",
                    "Тревога при отсутствии вмешательства.",
                  )
                : t(
                    "The verdict describes the endpoint’s behavior. Its cause may be elsewhere.",
                    "Вывод описывает поведение API. Причину он не устанавливает.",
                  )}
          </p>
        </section>
      )}
      <section className="sheet signals">
        <div className="cap">
          <h3>{t("Signal contributions", "Вклад сигналов")}</h3>
          <span className="tiny">{t("After each batch", "После порции")}</span>
        </div>
        <div className="signal labels">
          <span>{t("Measure", "Признак")}</span>
          <span>B ↑</span>
          <span>B ↓</span>
          <span>{t("Pairs", "Пары")}</span>
          <span>{t("Weight × E", "Вес × E")}</span>
        </div>
        {["tokens", "marker", "format", "accuracy", "context", "joint"].map(
          (k) => {
            const d = signals[k];
            return (
              <div className="signal" key={k}>
                <span>{label(k, t)}</span>
                <code>{d?.up ?? "–"}</code>
                <code>{d?.down ?? "–"}</code>
                <code>{d?.observed ?? "–"}</code>
                <b>{d ? fmtE(d.contribution) : "–"}</b>
              </div>
            );
          },
        )}
      </section>
    </div>
  );
}
