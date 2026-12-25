import { useEffect, useRef, useState } from "react";
import { Code2, Globe2, Moon, Sun } from "lucide-react";
import { request } from "./api";
import { Lab } from "./Lab";
import { Landing } from "./Landing";
import type { Lang } from "./text";
import type { Resource } from "./types";

const here = location.hash;
const initialKey =
  new URLSearchParams(here.split("?")[1] || "").get("key") ?? "";
if (here) history.replaceState(null, "", location.pathname);
const source = "https://github.com/GhostCorpTech/reply-canary";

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

export function App() {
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
