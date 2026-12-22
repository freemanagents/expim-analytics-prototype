import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <p style={{ fontFamily: "sans-serif", padding: 24 }}>Каркас развёрнут, интерфейс в работе.</p>
  </StrictMode>,
);
