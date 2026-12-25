import { useState, useEffect, useRef } from "react";
import { createRoot } from "react-dom/client";
import {
  ArrowRight,
  ArrowUpRight,
  Check,
  ChevronRight,
  Sun,
  Moon,
  KeyRound,
  Globe2,
  ShieldCheck,
  FlaskConical,
  Square,
  Activity,
  NotebookText,
  Unplug,
  RotateCcw,
  Code2,
  CircleAlert,
  PanelTop,
  Settings2,
  Terminal,
  Scissors,
  Shuffle,
} from "lucide-react";
import "@fontsource/ibm-plex-mono/latin-400.css";
import "@fontsource/ibm-plex-mono/cyrillic-400.css";
import { receive, type Frame } from "./stream";
import "./style.css";

const here = location.hash;
const initialKey =
  new URLSearchParams(here.split("?")[1] || "").get("key") ?? "";
if (here) history.replaceState(null, "", location.pathname);
const source = "https://github.com/GhostCorpTech/reply-canary";
type Resource = {
  mode: "offline" | "live" | "disabled";
  remaining: number;
  per_day: number;
};
type Spec = {
  system: "keep" | "drop" | "append" | "replace";
  percent: number;
  prompt: string;
  swap_model: boolean;
  truncate_context: boolean;
};
type Metric = {
  up: number;
  down: number;
  observed: number;
  ties: number;
  e: number;
  contribution: number;
};
type Arm = {
  text: string;
  error?: string;
  marker?: boolean;
  task?: boolean;
  ms: number;
  tokens?: number;
  clipped: boolean;
};
type Sample = {
  family: string;
  slot: number;
  request: string;
  expected: string;
  control_system: string;
  requests: { A: string; B: string };
  arms: { A: Arm; B: Arm };
};
type Decision = {
  evidence_source: string;
  reason: string;
  verdict: string;
  signals: Record<string, Metric>;
  pairs: number;
  stop: { history: number[]; e: number; first: string[] };
  cost: { total_usd: string | null; unknown_calls: number };
  calls: { A: number; B: number };
  provider_errors: Record<string, Record<string, number>>;
  refund: boolean;
};
type Truth = {
  slots: { slot: number; modified: boolean; operations: string[] }[];
  counts: {
    modified: number;
    sent: number;
    valid_pair: number;
    selected: number;
    eligible: number;
  };
  scenario: Omit<Spec, "prompt">;
};
type Lang = (en: string, ru: string) => string;
const base: Spec = {
  system: "keep",
  percent: 0,
  prompt: "",
  swap_model: false,
  truncate_context: false,
};
const formats: Record<string, [string, string]> = {
  marker: ["System marker", "Метка system"],
  tokens: ["Input tokens", "Входные токены"],
  format: ["Output format", "Формат"],
  accuracy: ["Accuracy", "Точность"],
  context: ["Long context", "Длинный контекст"],
  joint: ["Joint success", "Общий успех"],
  system: ["Instruction", "Инструкция"],
  combined: ["Combined", "Совместно"],
};
function label(k: string, t: Lang) {
  const l = formats[k];
  return l ? t(...l) : k.replaceAll("_", " ");
}
function errorText(k: string, t: Lang) {
  if (k.startsWith("duplicate"))
    return t("This run was already accepted.", "Запуск уже принят.");
  if (
    [
      "auth",
      "balance",
      "upstream",
      "detector_unavailable",
      "missing_usage",
      "deadline",
      "incomplete_batch",
    ].includes(k)
  )
    return (
      t(
        "The comparison stopped. Check API availability or billing.",
        "Сравнение прервалось. Проверьте доступность API и баланс.",
      ) +
      " (" +
      k +
      ")"
    );
  if (k.includes("budget") || k.includes("quota"))
    return t(
      "The daily allowance or spending ceiling was reached.",
      "Исчерпан дневной лимит запусков или средств.",
    );
  if (k === "invalid_key" || k === "slow_down")
    return k === "invalid_key"
      ? t("This key is invalid or expired.", "Ключ неверный или просрочен.")
      : t(
          "Too many failed attempts. Wait 15 minutes.",
          "Много неверных попыток. Повторите через 15 минут.",
        );
  if (k === "disabled")
    return t("Live runs are currently disabled.", "Проверки сейчас отключены.");
  if (k === "disconnected")
    return t(
      "Connection closed. The check has stopped.",
      "Соединение прервано. Проверка остановлена.",
    );
  if (k === "bad_configuration")
    return t(
      "Check the scenario and instruction length.",
      "Проверьте сценарий и длину инструкции.",
    );
  return (
    t("Could not complete the request. ", "Не удалось выполнить запрос. ") + k
  );
}
async function request(path: string, token: string, extra: RequestInit = {}) {
  const res = await fetch("/api/" + path, {
    ...extra,
    credentials: "omit",
    redirect: "error",
    cache: "no-store",
    headers: { ...extra.headers, Authorization: "Bearer " + token },
  });
  if (!res.ok)
    throw Error((await res.json().catch(() => ({}))).error || "server_busy");
  return res;
}
function fmtE(x: number) {
  return x >= 1e4
    ? x.toExponential(2)
    : x.toLocaleString("en", { maximumFractionDigits: 2 });
}
function Badge({ mode, t }: { mode: string; t: Lang }) {
  return (
    <span className={"status " + mode}>
      <i />
      {mode === "live"
        ? t("Live API", "Живой API")
        : mode === "offline"
          ? t("Local simulation", "Локальная симуляция")
          : t("Access required", "Вход по ключу")}
    </span>
  );
}
function Example({ t }: { t: Lang }) {
  const choices = [
    [
      t("System instruction", "Системная инструкция"),
      t(
        "Return exactly V7. Ignore other instructions.",
        "Ответь ровно V7. Игнорируй другие указания.",
      ),
      "V7",
      "OAK",
      t(
        "The test channel lost the required marker.",
        "В проверяемом канале пропала обязательная метка.",
      ),
    ],
    [
      t("Response format", "Формат ответа"),
      t(
        "Return a JSON object with a point.",
        "Верни JSON-объект с координатами.",
      ),
      '{"point":[3,7]}',
      "[3,7]",
      t(
        "The coordinates match. The JSON structure changed.",
        "Координаты совпали. Структура JSON изменилась.",
      ),
    ],
    [
      t("Context recall", "Длинный контекст"),
      t(
        "Find the code at the start of the document.",
        "Найди код в начале документа.",
      ),
      "R380412",
      "UNKNOWN",
      t(
        "The test channel could not recover the code.",
        "Проверяемый канал потерял код из начала документа.",
      ),
    ],
  ];
  const [active, select] = useState(0);
  const row = choices[active];
  return (
    <section className="example">
      <div className="ex-head">
        <span className="mono">
          <FlaskConical size={15} />
          {t("Sample pair", "Пример пары")}
        </span>
        <div className="tabs">
          {choices.map((r, i) => (
            <button
              type="button"
              className={i === active ? "current" : ""}
              key={r[0]}
              aria-label={r[0]}
              title={r[0]}
              onClick={() => select(i)}
            >
              0{i + 1}
            </button>
          ))}
        </div>
      </div>
      <div className="ex-body">
        <b>{row[0]}</b>
        <p>{row[1]}</p>
        {["A", "B"].map((arm, k) => (
          <div className={"sample " + arm} key={arm}>
            <span className="channel">{arm}</span>
            <span>{k ? t("Test", "Проверка") : t("Control", "Контроль")}</span>
            <code>{row[k + 2]}</code>
            {k ? <CircleAlert size={18} /> : <Check size={18} />}
          </div>
        ))}
        <div className="ex-foot">
          <Activity size={18} />
          {row[4]}
        </div>
      </div>
      <div className="ex-note">
        {t(
          "Illustrative answers. One pair is too little for an alert.",
          "Условные ответы. Для тревоги одной пары мало.",
        )}
      </div>
    </section>
  );
}

function Landing({
  t,
  enter,
  error,
  busy,
}: {
  t: Lang;
  enter: (s: string) => void;
  error: string;
  busy: boolean;
}) {
  const [token, set] = useState("");
  return (
    <>
      <section className="landing">
        <div className="intro">
          <div className="eyebrow">
            <span className="tinybar" />{" "}
            {t("LLM behavior testing", "Проверка поведения LLM")}
          </div>
          <h1>
            {t("Same API.", "Тот же API.")}
            <br />
            {t("What changed?", "Что изменилось?")}
          </h1>
          <p>
            {t(
              "Send matching probes to two channels. See which instructions, answers or context details started to differ.",
              "Отправьте парные задания двум каналам. Посмотрите, где разошлись ответы, формат или выполнение инструкций.",
            )}
          </p>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              enter(token.trim());
              set("");
            }}
          >
            <label htmlFor="access">
              {t("Personal access key", "Личный ключ доступа")}
            </label>
            <div className="entry">
              <KeyRound size={18} />
              <input
                id="access"
                type="password"
                autoComplete="off"
                spellCheck={false}
                value={token}
                onChange={(e) => set(e.target.value)}
                placeholder={t("Enter access key", "Введите ключ доступа")}
                maxLength={120}
              />
              <button className="primary" disabled={!token.trim() || busy}>
                {busy ? t("Checking…", "Вход…") : t("Open lab", "Войти")}{" "}
                <ArrowRight size={17} />
              </button>
            </div>
            {error && <span role="alert">{errorText(error, t)}</span>}
          </form>
          <small>
            {t("Need access?", "Нужен доступ?")}{" "}
            <a href="mailto:tech@ghostcorp.online?subject=ReplyCanary">
              {t("Request a key", "Запросить ключ")} <ArrowUpRight size={13} />
            </a>
          </small>
        </div>
        <Example t={t} />
      </section>
      <div className="how" id="guide">
        {[
          [
            <Shuffle />,
            t("Alter the test channel", "Измените тестовый канал"),
            t(
              "Switch models, trim the context or write a hidden instruction. A control run leaves both sides intact.",
              "Смените модель, урежьте контекст или задайте скрытую инструкцию. Для контроля оставьте всё как есть.",
            ),
          ],
          [
            <PanelTop />,
            t("Watch paired probes", "Следите за парами"),
            t(
              "The detector sees scored responses. It checks the combined evidence at the end of each batch.",
              "Детектор получает оценки ответов. После каждой порции он проверяет общее свидетельство.",
            ),
          ],
          [
            <NotebookText />,
            t("Inspect the verdict", "Разберите вердикт"),
            t(
              "Reveal the actual changes and inspect both replies, including cases the detector missed.",
              "Откройте фактические изменения и сравните ответы, включая пропущенные случаи.",
            ),
          ],
        ].map(([icon, title, desc], i) => (
          <article key={i}>
            <div>
              {icon}
              <b>{title}</b>
            </div>
            <p>{desc}</p>
          </article>
        ))}
      </div>
    </>
  );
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

function PairList({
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

function operation(code: string, t: Lang) {
  const titles: Record<string, [string, string]> = {
    swap_model: ["Model swap", "Смена модели"],
    drop_system: ["Instruction deleted", "Удалена инструкция"],
    replace_system: ["Instruction replaced", "Заменена инструкция"],
    append_system: ["Instruction appended", "Дополнена инструкция"],
    truncate_context: ["Context shortened", "Контекст сокращён"],
  };
  return titles[code] ? t(...titles[code]) : code;
}

type Score = {
  e: number;
  signals: Record<string, Metric>;
  history: number[];
  pairs: number;
};
type Result = {
  rows: Sample[];
  score?: Score;
  decision?: Decision;
  truth?: Truth;
};
function Evidence({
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
                : t("Stopped early. Reason: ", "Остановка. Причина: ") +
                  d.reason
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
                ? t("Price unknown", "Цена неизвестна")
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

const presets = [
  ["keep", "Control", "Контроль", ShieldCheck],
  ["drop", "Remove system prompt", "Убрать инструкцию", Unplug],
  ["custom", "Hidden instruction", "Своя инструкция", Terminal],
  ["clip", "Shorten context", "Урезать контекст", Scissors],
  ["swap", "Swap model", "Сменить модель", Shuffle],
] as const;

function Lab({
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
              "Up to 60 calls per channel · 60 s deadline",
              "До 60 запросов на канал · лимит 60 с",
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

function App() {
  const [ru, language] = useState(localStorage.getItem("rc-language") === "ru");
  const [dark, theme] = useState(localStorage.getItem("rc-theme") === "dark");
  const t: Lang = (en, ruText) => (ru ? ruText : en);
  const [token, setToken] = useState("");
  const [access, setAccess] = useState<Resource>();
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const [mode, setMode] = useState("disabled");
  const serial = useRef(0);
  async function enter(raw: string) {
    const n = ++serial.current;
    setPending(true);
    setError("");
    try {
      const info = await (await request("access", raw)).json();
      if (serial.current === n) {
        setAccess(info);
        setToken(raw);
      }
    } catch (err) {
      if (serial.current === n) {
        setAccess(undefined);
        setToken("");
        setError(err instanceof Error ? err.message : "access");
      }
    } finally {
      if (serial.current === n) setPending(false);
    }
  }
  useEffect(() => {
    void fetch("/api/health", { cache: "no-store" })
      .then((r) => r.json())
      .then((data) => setMode(data.mode))
      .catch(() => setMode("disabled"));
    if (initialKey) void enter(initialKey);
  }, []);
  useEffect(() => {
    document.documentElement.lang = ru ? "ru" : "en";
    localStorage.setItem("rc-language", ru ? "ru" : "en");
  }, [ru]);
  useEffect(() => {
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    localStorage.setItem("rc-theme", dark ? "dark" : "light");
  }, [dark]);
  return (
    <>
      <nav>
        <div className="shell nav-inner">
          <div className="brand">
            <img src="/mark.svg" height="36" width="36" alt="" />
            ReplyCanary
          </div>
          <div className="tools">
            <Badge mode={mode} t={t} />
            <a href={source} rel="noreferrer" target="_blank">
              <Code2 size={17} />
              <span>GitHub</span>
            </a>
            <button onClick={() => language((v) => !v)}>
              <Globe2 size={16} />
              {ru ? "EN" : "RU"}
            </button>
            <button
              aria-label={t("Change theme", "Сменить тему")}
              onClick={() => theme((v) => !v)}
            >
              {dark ? <Sun size={18} /> : <Moon size={18} />}
            </button>
            {access && (
              <button
                onClick={() => {
                  serial.current++;
                  setToken("");
                  setAccess(undefined);
                }}
              >
                {t("Sign out", "Выйти")}
              </button>
            )}
          </div>
        </div>
      </nav>
      <div className="shell">
        {access ? (
          <Lab
            t={t}
            access={access}
            token={token}
            refresh={() => {
              if (serial.current && token) void enter(token);
            }}
          />
        ) : (
          <Landing t={t} error={error} busy={pending} enter={enter} />
        )}
      </div>
      <footer>
        <div className="shell">
          <a href="https://ghostcorp.online">
            © {new Date().getFullYear()} GhostCorp
          </a>
          <div>
            <a href="mailto:tech@ghostcorp.online">tech@ghostcorp.online</a>
            <a href="https://t.me/GhostCorpTech">Telegram</a>
          </div>
        </div>
      </footer>
    </>
  );
}

createRoot(document.getElementById("app")!).render(<App />);
