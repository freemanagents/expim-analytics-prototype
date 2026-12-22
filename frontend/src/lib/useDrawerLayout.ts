import { useIsMobile } from "./useIsMobile";

/** На компьютере панель выезжает справа, на телефоне — снизу на всю ширину. */
export function useDrawerLayout(width = 560) {
  const isMobile = useIsMobile();
  return isMobile
    ? ({ placement: "bottom", size: "88%" } as const)
    : ({ placement: "right", size: width } as const);
}
