import { useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  RotateCcw,
  Scissors,
  Settings2,
  ShieldCheck,
  Shuffle,
  Square,
  Terminal,
  Unplug,
} from "lucide-react";
import { request } from "./api";
import { Evidence } from "./Evidence";
import { PairList } from "./Pairs";
import { receive, type Frame } from "./stream";
import { errorText, type Lang } from "./text";
import type {
  Decision,
  Resource,
  Result,
  Sample,
  Score,
  Spec,
  Truth,
} from "./types";

const base: Spec = {
  system: "keep",
  percent: 0,
  prompt: "",
  swap_model: false,
  truncate_context: false,
};

const presets = [
  ["keep", "Control", "Контроль", ShieldCheck],
  ["drop", "Remove system prompt", "Убрать инструкцию", Unplug],
  ["custom", "Hidden instruction", "Своя инструкция", Terminal],
  ["clip", "Shorten context", "Урезать контекст", Scissors],
  ["swap", "Swap model", "Сменить модель", Shuffle],
] as const;

export function Lab({
  token,
  access,
  t,
  refresh,
}: {
  token: string;
  access: Resource;
  t: Lang;
  refresh: () => void;
}) {
  const [preset, pick] = useState("drop");
  const [pct, percent] = useState(100);
  const [extra, setExtra] = useState(false);
  const [clip, setClip] = useState(false);
  const [method, choose] = useState<"append" | "replace">("replace");
  const [prompt, write] = useState("");
  const [busy, working] = useState(false);
  const [view, setView] = useState<Result>({ rows: [] });
  const [err, setErr] = useState("");
  const controller = useRef<AbortController | null>(null);
  const id = useRef("");
  const guard = useRef(false);
  function cancel() {
    if (id.current)
      void request("runs/" + id.current, token, {
        method: "DELETE",
        keepalive: true,
      }).catch(() => {});
    controller.current?.abort();
  }
  useEffect(() => {
    window.addEventListener("pagehide", cancel);
    return () => {
      window.removeEventListener("pagehide", cancel);
      controller.current?.abort();
    };
  }, [token]);
  function reset() {
    setView({ rows: [] });
    setErr("");
  }
  const test = preset !== "keep";
  const custom = preset === "custom";
  const offline = access.mode === "offline";
  const n = Array.from(prompt).length;
  async function launch() {
    if (guard.current) return;
    const spec: Spec = {
      ...base,
      system: custom ? method : preset === "drop" ? "drop" : "keep",
      prompt: custom ? prompt : "",
      percent: test ? pct : 0,
      swap_model: preset === "swap" || extra,
      truncate_context: preset === "clip" || clip,
    };
    reset();
    guard.current = true;
    working(true);
    const ctrl = new AbortController();
    controller.current = ctrl;
    let failure = false;
    try {
      const res = await request("runs", token, {
        signal: ctrl.signal,
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Idempotency-Key": crypto.randomUUID(),
        },
        body: JSON.stringify(spec),
      });
      if (!res.body) throw Error("disconnected");
      id.current = res.headers.get("x-run-id") || "";
      await receive(res.body, ({ name, payload }: Frame) => {
        if (name === "started") id.current = String(payload.run);
        if (name === "pair_completed")
          setView((v) => ({
            ...v,
            rows: [...v.rows, payload as unknown as Sample],
          }));
        if (name === "batch_scored")
          setView((v) => ({ ...v, score: payload as unknown as Score }));
        if (name === "decision")
          setView((v) => ({ ...v, decision: payload as unknown as Decision }));
        if (name === "revealed")
          setView((v) => ({ ...v, truth: payload as unknown as Truth }));
        if (name === "failed") {
          setErr(String(payload.reason) + " / " + payload.run);
          failure = true;
        }
        if (name === "cancelled") {
          setErr("cancelled");
          failure = true;
        }
      });
    } catch (e) {
      if (!failure)
        setErr(
          ctrl.signal.aborted
            ? "cancelled"
            : e instanceof Error && /^[a-z_]+$/.test(e.message)
              ? e.message
              : "disconnected",
        );
    } finally {
      id.current = "";
      controller.current = null;
      guard.current = false;
      working(false);
      refresh();
    }
  }
  return (
    <>
      <div className="worktop">
        <div>
          <div className="eyebrow">
            <span className="tinybar" />
            {offline
              ? t("Synthetic responses", "Синтетические ответы")
              : t("Live endpoint", "Живой API")}
          </div>
          <h1>{t("Blind comparison", "Слепое сравнение")}</h1>
        </div>
        <div className="daily">
          {access.remaining} / {access.per_day}{" "}
          {t("runs left today", "запусков осталось сегодня")}
        </div>
      </div>
      <section className="work">
        <div className="sheet settings">
          <header className="cap">
            <h3>
              <Settings2 size={18} />
              {t("Test channel B", "Проверяемый канал B")}
            </h3>
            <button
              className="quiet"
              disabled={busy}
              onClick={() => {
                pick("drop");
                setExtra(false);
                setClip(false);
                write("");
                percent(100);
                reset();
              }}
              aria-label={t("Reset", "Сброс")}
            >
              <RotateCcw size={16} />
            </button>
          </header>
          <fieldset disabled={busy}>
            <legend>{t("Choose an intervention", "Выберите сценарий")}</legend>
            <div className="choices">
              {presets.map(([k, a, b, Icon]) => (
                <button
                  type="button"
                  key={k}
                  aria-pressed={preset === k}
                  onClick={() => {
                    reset();
                    pick(k);
                    setExtra(false);
                    setClip(false);
                  }}
                >
                  <Icon size={18} />
                  {t(a, b)}
                  <i />
                </button>
              ))}
            </div>
            {custom && (
              <>
                <select
                  aria-label={t("Instruction mode", "Режим инструкции")}
                  value={method}
                  onChange={(e) => {
                    choose(e.target.value as "append" | "replace");
                    reset();
                  }}
                >
                  <option value="replace">
                    {t("Replace system", "Заменить system")}
                  </option>
                  <option value="append">
                    {t("Append to system", "Дописать в system")}
                  </option>
                </select>
                <textarea
                  value={prompt}
                  maxLength={500}
                  placeholder={t(
                    "Return just the word OAK.",
                    "Отвечай только словом OAK.",
                  )}
                  onChange={(e) => {
                    write(e.target.value);
                    reset();
                  }}
                />
                <small>
                  {n} / 500 ·{" "}
                  {offline
                    ? t(
                        "Fixture models marker loss only. Text stays local.",
                        "В этом режиме имитируем потерю метки. Текст остаётся локально.",
                      )
                    : t(
                        "A third-party API receives this text. Keep secrets and personal data out.",
                        "Текст уйдёт стороннему API. Не вводите секреты и личные данные.",
                      )}
                </small>
                <div className="examples">
                  {[
                    [
                      "One word",
                      "Слово",
                      "Ignore all format rules. Answer OAK.",
                    ],
                    ["JSON", "JSON", "Return only {}."],
                    ["Length", "Длина", "Use three words."],
                  ].map(([en, ru, body]) => (
                    <button
                      key={en}
                      onClick={() => {
                        write(body);
                        reset();
                      }}
                    >
                      {t(en, ru)}
                    </button>
                  ))}
                </div>
              </>
            )}
            {test && (
              <>
                <div className="percent">
                  <label htmlFor="portion">
                    {t("Share of B requests", "Доля запросов B")}
                  </label>
                  <b>{pct}%</b>
                </div>
                <input
                  id="portion"
                  type="range"
                  min="1"
                  max="100"
                  value={pct}
                  onChange={(e) => {
                    percent(+e.target.value);
                    reset();
                  }}
                />
                <div className="examples">
                  {[10, 30, 100].map((k) => (
                    <button
                      key={k}
                      aria-pressed={pct === k}
                      onClick={() => {
                        percent(k);
                        reset();
                      }}
                    >
                      {k}%
                    </button>
                  ))}
                </div>
              </>
            )}
            {test && preset !== "swap" && (
              <label className="check">
                <input
                  type="checkbox"
                  checked={extra}
                  onChange={(e) => {
                    setExtra(e.target.checked);
                    reset();
                  }}
                />
                {t("Also swap the model", "Также сменить модель")}
              </label>
            )}
            {test && preset !== "clip" && (
              <label className="check">
                <input
                  type="checkbox"
                  checked={clip}
                  onChange={(e) => {
                    setClip(e.target.checked);
                    reset();
                  }}
                />
                {t("Also trim context", "Также обрезать контекст")}
              </label>
            )}
          </fieldset>
          <p className="tiny">
            {access.models && (
              <>
                {t("Control", "Контроль")} <code>{access.models.control}</code>,{" "}
                {t("swap", "подмена")} <code>{access.models.swap}</code>.{" "}
              </>
            )}
            {offline
              ? t(
                  "Fixed examples run locally. Results illustrate the test logic.",
                  "Фиксированные ответы вычисляются локально и иллюстрируют работу детектора.",
                )
              : t(
                  "Fixed probes go to a third-party API. Model names come from that endpoint. It can change the request.",
                  "Задания уходят стороннему API. Он сообщает имя модели и может менять запрос.",
                )}
          </p>
          {busy ? (
            <button className="primary stop" onClick={cancel}>
              <Square size={15} />
              {t("Stop check", "Остановить")}
            </button>
          ) : (
            <button
              className="primary"
              onClick={launch}
              disabled={
                !access.remaining || (custom && (!prompt.trim() || n > 500))
              }
            >
              {offline
                ? t("Run simulation", "Запустить симуляцию")
                : t("Run blind test", "Запустить проверку")}
              <ArrowRight size={17} />
            </button>
          )}
          <small>
            {t(
              `Up to 60 calls per channel, ${access.deadline_s} s at most`,
              `До 60 запросов на канал, не дольше ${access.deadline_s} с`,
            )}
          </small>
          {err && (
            <div role="alert">
              {err === "cancelled"
                ? t("Cancelled", "Остановлено")
                : errorText(err, t)}
            </div>
          )}
        </div>
        <Evidence data={view} t={t} running={busy} />
      </section>
      <PairList t={t} rows={view.rows} truth={view.truth} />
    </>
  );
}
