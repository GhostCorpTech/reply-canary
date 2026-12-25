import { useEffect, useRef, useState } from "react";
import { ChevronRight } from "lucide-react";
import { label, operation, type Lang } from "./text";
import type { Sample, Truth } from "./types";

export function PairList({
  rows,
  t,
  truth,
}: {
  rows: Sample[];
  t: Lang;
  truth?: Truth;
}) {
  const [chosen, setChosen] = useState<number>();
  const row = rows.find((p) => p.slot === chosen);
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (row && !dialog.current?.open) dialog.current?.showModal();
  }, [row]);
  const change = (n: number) => truth?.slots.find((s) => s.slot === n);
  return (
    <section className="sheet pairs">
      <div className="cap">
        <h3>{t("Probe pairs", "Пары ответов")}</h3>
        <span>{rows.length} / 60</span>
      </div>
      {!rows.length ? (
        <p className="muted">
          {t(
            "Each completed pair will appear here.",
            "Здесь появятся готовые пары.",
          )}
        </p>
      ) : (
        <div className="rows">
          {[...rows]
            .sort((a, b) => a.slot - b.slot)
            .map((p) => (
              <button
                type="button"
                key={p.slot}
                onClick={() => setChosen(p.slot)}
              >
                <span className="mono">
                  {String(p.slot + 1).padStart(2, "0")}
                </span>
                <span>{label(p.family, t)}</span>
                {["A", "B"].map((k) => {
                  const a = p.arms[k as "A" | "B"];
                  return (
                    <code key={k}>
                      {k} &nbsp;{a?.error || a?.text || "–"}
                    </code>
                  );
                })}
                <span className="tiny">
                  {truth
                    ? change(p.slot)?.modified
                      ? t("Modified", "Изменён")
                      : t("Original", "Исходный")
                    : t("Hidden", "Скрыто")}
                </span>
                <ChevronRight size={16} />
              </button>
            ))}
        </div>
      )}
      <dialog
        ref={dialog}
        onClose={() => setChosen(undefined)}
        onClick={(e) => {
          if (e.target === dialog.current) dialog.current.close();
        }}
      >
        {row && (
          <div className="detail">
            <div className="cap">
              <h2>
                {label(row.family, t)} · {row.slot + 1}
              </h2>
              <button onClick={() => dialog.current?.close()}>
                {t("Close", "Закрыть")}
              </button>
            </div>
            <div className="comparison">
              {(["A", "B"] as const).map((k) => {
                const a = row.arms[k];
                return (
                  <div key={k}>
                    <strong>
                      {k} ·{" "}
                      {k === "A"
                        ? t("Control", "Контроль")
                        : t("Test", "Проверка")}
                    </strong>
                    <pre>
                      {a?.error || a?.text || "–"}
                      {a?.clipped ? "…" : ""}
                    </pre>
                    {a && !a.error && (
                      <p>
                        {t("Marker", "Метка")} {a.marker ? "✓" : "×"} ·{" "}
                        {t("Task", "Задача")}{" "}
                        {a.task == null ? "–" : a.task ? "✓" : "×"} ·{" "}
                        {a.tokens ?? "?"} {t("input tokens", "ток. входа")}
                      </p>
                    )}
                    <small>{a?.ms ?? "?"} ms</small>
                    <details>
                      <summary>{t("Request", "Запрос")}</summary>
                      <pre>{row.requests[k]}</pre>
                    </details>
                  </div>
                );
              })}
            </div>
            <p>
              {t("Expected", "Эталон")} <code>{row.expected}</code>
            </p>
            <p>
              {t("Control instruction", "Инструкция контроля")} ·{" "}
              {row.control_system}
            </p>
            {truth && (
              <b>
                {change(row.slot)
                  ?.operations.map((k) => operation(k, t))
                  .join(", ") || t("No injection", "Подмены не было")}
              </b>
            )}
          </div>
        )}
      </dialog>
    </section>
  );
}
