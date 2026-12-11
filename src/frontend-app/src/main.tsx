import "@fontsource-variable/geist";
import "./styles.css";

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";

import { App } from "./App";
import { watchInput } from "./motion";

// whether the reader last used a key or a pointer: a key gets no motion (styles.css, its last section)
watchInput();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </StrictMode>,
);
