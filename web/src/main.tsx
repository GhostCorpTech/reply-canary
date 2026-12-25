import { createRoot } from "react-dom/client";
import "@fontsource/ibm-plex-mono/latin-400.css";
import "@fontsource/ibm-plex-mono/cyrillic-400.css";
import { App } from "./App";
import "./style.css";

createRoot(document.getElementById("app")!).render(<App />);
