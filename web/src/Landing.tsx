import { useState } from "react";
import {
  Activity,
  ArrowRight,
  ArrowUpRight,
  Check,
  CircleAlert,
  FlaskConical,
  KeyRound,
  NotebookText,
  PanelTop,
  Shuffle,
} from "lucide-react";
import { errorText, type Lang } from "./text";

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

export function Landing({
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
