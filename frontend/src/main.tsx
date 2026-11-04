import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import "./styles/tokens.css";
import "./styles/base.css";
import "./styles/daylight.css";
import "./styles/start.css";
import "./styles/profile.css";
import "./styles/interview.css";
import "./styles/report.css";
import "./styles/account.css";
import "./styles/history.css";
import "./styles/me.css";
import "./styles/landing.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
