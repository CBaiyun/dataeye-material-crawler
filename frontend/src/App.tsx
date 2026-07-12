import { Link, Outlet } from "react-router-dom";

export default function App() {
  return (
    <div className="app">
      <header className="topbar">
        <Link to="/" className="brand">
          🎬 视频本地化工具 <span className="tag">Phase 1 · 韩语</span>
        </Link>
      </header>
      <main className="content">
        <Outlet />
      </main>
    </div>
  );
}
