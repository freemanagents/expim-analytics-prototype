// Форматирование для интерфейса. В API деньги — целые копейки, пользователь видит рубли.

const NBSP = "\u00a0";
const MINUS = "\u2212";

const whole = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 0 });
const withKopecks = new Intl.NumberFormat("ru-RU", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const percent = new Intl.NumberFormat("ru-RU", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const share = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 0 });

function groups(text: string): string {
  // Разные версии ICU ставят между разрядами разные пробелы — приводим к неразрывному.
  return text.replace(/[\s\u202f]/g, NBSP);
}

/** 690000 → «6 900 ₽»; копейки показываются, только когда они есть. */
export function money(kopecks: number): string {
  const abs = Math.abs(kopecks);
  const text = abs % 100 === 0 ? whole.format(abs / 100) : withKopecks.format(abs / 100);
  return `${kopecks < 0 ? MINUS : ""}${groups(text)}${NBSP}₽`;
}

/** Для расшифровок, где важен знак: «+3 000 ₽» / «−800 ₽». */
export function signedMoney(kopecks: number): string {
  return kopecks > 0 ? `+${money(kopecks)}` : money(kopecks);
}

export function marginText(value: number | null): string {
  if (value === null) return "—";
  return `${value < 0 ? MINUS : ""}${groups(percent.format(Math.abs(value)))}${NBSP}%`;
}

export function shareText(part: number, total: number): string {
  if (total <= 0) return "—";
  return `${share.format((part / total) * 100)}${NBSP}%`;
}

export function quantity(value: number): string {
  return `${groups(whole.format(value))}${NBSP}шт`;
}

/** «2026-12-05» → «05.12.2026». */
export function fullDate(iso: string): string {
  const [year, month, day] = iso.split("-");
  return `${day}.${month}.${year}`;
}

/** «2026-12-05» → «05.12». */
export function shortDate(iso: string): string {
  const [, month, day] = iso.split("-");
  return `${day}.${month}`;
}

/** Время из журнала синхронизации хранится в UTC — показываем в часовом поясе пользователя. */
export function localDateTime(utc: string): string {
  const date = new Date(`${utc.replace(" ", "T")}Z`);
  if (Number.isNaN(date.getTime())) return utc;
  return date.toLocaleString("ru-RU", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export function periodText(from?: string | null, to?: string | null): string {
  if (from && to) return from === to ? `за ${fullDate(from)}` : `с ${fullDate(from)} по ${fullDate(to)}`;
  if (from) return `с ${fullDate(from)}`;
  if (to) return `по ${fullDate(to)}`;
  return "за весь период";
}

/** Рубли из поля ввода → копейки для API. */
export function toKopecks(rubles: number | null | undefined): number {
  return Math.round((rubles ?? 0) * 100);
}

const PLURAL_RULES = new Intl.PluralRules("ru-RU");

/** plural(3, ["продажа", "продажи", "продаж"]) → «3 продажи». */
export function plural(count: number, forms: [string, string, string]): string {
  const rule = PLURAL_RULES.select(count);
  const word = rule === "one" ? forms[0] : rule === "few" ? forms[1] : forms[2];
  return `${groups(whole.format(count))}${NBSP}${word}`;
}
