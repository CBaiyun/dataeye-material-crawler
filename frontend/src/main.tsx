import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import App from "./App";
import EditorPage from "./pages/EditorPage";
import HomePage from "./pages/HomePage";
import "./index.css";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<App />}>
          <Route index element={<HomePage />} />
          <Route path="project/:id" element={<EditorPage />} />
        </Route>
      </Routes>
    </BrowserRouter>
  </React.StrictMode>
);
