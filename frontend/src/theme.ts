import type { ThemeConfig } from "antd";

// Цвет в интерфейсе несут только данные; сам интерфейс — «чернила» на светлом фоне.
export const palette = {
  ink: "#17202B",
  page: "#F4F6F8",
  surface: "#FFFFFF",
  muted: "#5F6B7A",
  line: "#E3E7EC",
  positive: "#006C10",
  negative: "#DC3C3D",
  // Ряды диаграммы расходов: три первых цвета категориальной палитры, порядок фиксирован.
  series: ["#257DE0", "#F47230", "#00B894"],
} as const;

export const theme: ThemeConfig = {
  token: {
    colorPrimary: palette.ink,
    colorInfo: palette.ink,
    colorLink: palette.ink,
    colorTextBase: palette.ink,
    colorTextSecondary: palette.muted,
    colorBgLayout: palette.page,
    colorBorderSecondary: palette.line,
    colorSuccess: palette.positive,
    colorError: palette.negative,
    borderRadius: 8,
    fontFamily: '"Onest Variable", system-ui, -apple-system, "Segoe UI", Roboto, sans-serif',
    fontSize: 15,
    controlHeight: 40,
  },
  components: {
    Table: { headerBg: "transparent", headerColor: palette.muted, headerSplitColor: "transparent" },
    Segmented: { trackBg: "#E9EDF1" },
  },
};
