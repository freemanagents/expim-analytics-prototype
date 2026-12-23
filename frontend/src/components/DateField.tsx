import { DatePicker, Input } from "antd";
import dayjs from "dayjs";

import { useIsMobile } from "../lib/useIsMobile";

interface Props {
  value?: string;
  onChange?: (value: string | undefined) => void;
  placeholder?: string;
  allowClear?: boolean;
  "aria-label"?: string;
  id?: string;
}

/** Дата в формате ГГГГ-ММ-ДД. На телефоне — системный выбор даты, на компьютере — календарь. */
export function DateField({ value, onChange, placeholder, allowClear = true, id, ...rest }: Props) {
  const isMobile = useIsMobile();
  if (isMobile) {
    return (
      <Input
        id={id}
        className="date-field"
        type="date"
        value={value ?? ""}
        min="2000-01-01"
        max="2100-12-31"
        aria-label={rest["aria-label"] ?? placeholder}
        onChange={(event) => onChange?.(event.target.value || undefined)}
      />
    );
  }
  return (
    <DatePicker
      id={id}
      className="date-field"
      value={value ? dayjs(value) : null}
      format="DD.MM.YYYY"
      placeholder={placeholder}
      allowClear={allowClear}
      aria-label={rest["aria-label"] ?? placeholder}
      onChange={(date) => onChange?.(date ? date.format("YYYY-MM-DD") : undefined)}
      // Enter подтверждает дату, набранную с клавиатуры, но не отправляет форму:
      // иначе операция сохранится раньше, чем заполнены остальные поля.
      onKeyDown={(event) => {
        if (event.key === "Enter") event.preventDefault();
      }}
    />
  );
}
