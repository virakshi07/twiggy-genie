import { createRoot } from "react-dom/client";
import Home from "./pages/Home";
import { Toaster } from "sonner";
import "./index.css";
createRoot(document.getElementById("root")!).render(
  <>
    <Home />
    <Toaster richColors />
  </>,
);
