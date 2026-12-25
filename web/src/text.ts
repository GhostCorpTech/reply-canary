export type Lang = (en: string, ru: string) => string;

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
export function label(k: string, t: Lang) {
  const l = formats[k];
  return l ? t(...l) : k.replaceAll("_", " ");
}
export function errorText(k: string, t: Lang) {
  if (k.startsWith("duplicate"))
    return t("This run was already accepted.", "Запуск уже принят.");
  if (
    [
      "auth",
      "balance",
      "upstream",
      "detector_unavailable",
      "gateway",
      "revoked",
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

export function operation(code: string, t: Lang) {
  const titles: Record<string, [string, string]> = {
    swap_model: ["Model swap", "Смена модели"],
    drop_system: ["Instruction deleted", "Удалена инструкция"],
    replace_system: ["Instruction replaced", "Заменена инструкция"],
    append_system: ["Instruction appended", "Дополнена инструкция"],
    truncate_context: ["Context shortened", "Контекст сокращён"],
  };
  return titles[code] ? t(...titles[code]) : code;
}

/** Why a check ended without a verdict. */
export function stopText(reason: string, t: Lang) {
  const known: Record<string, [string, string]> = {
    coverage: [
      "Too many replies were lost. The service was unstable.",
      "Потеряно слишком много ответов. Сервис работал нестабильно.",
    ],
    deadline: [
      "Time ran out before the plan was complete.",
      "Время вышло раньше, чем закончился план.",
    ],
    budget: ["The spending limit was reached.", "Достигнут денежный лимит."],
  };
  return known[reason] ? t(...known[reason]) : reason.replaceAll("_", " ");
}
