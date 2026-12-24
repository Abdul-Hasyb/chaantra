import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { Safe } from "./components/safety";
import "./styles.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Safe where="window"><App /></Safe>
  </StrictMode>,
);
