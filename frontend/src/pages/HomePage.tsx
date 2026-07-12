import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, Project } from "../api";

const STATUS_LABEL: Record<string, string> = {
  created: "已创建",
  processing: "处理中",
  review: "待校对",
  generating: "生成中",
  done: "已完成",
  error: "出错",
};

export default function HomePage() {
  const [projects, setProjects] = useState<Project[]>([]);
  const [name, setName] = useState("");
  const [targetLang, setTargetLang] = useState("ko");
  const [uploading, setUploading] = useState(false);
  const [err, setErr] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);
  const navigate = useNavigate();

  const refresh = () => api.listProjects().then(setProjects).catch(() => {});

  useEffect(() => {
    refresh();
    const t = setInterval(refresh, 3000);
    return () => clearInterval(t);
  }, []);

  const onUpload = async () => {
    const file = fileRef.current?.files?.[0];
    if (!file) {
      setErr("请先选择视频文件");
      return;
    }
    setErr("");
    setUploading(true);
    try {
      const p = await api.createProject(file, name || file.name, targetLang);
      navigate(`/project/${p.id}`);
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="home">
      <section className="card upload">
        <h2>上传视频</h2>
        <p className="muted">
          上传后自动：抽音频 → 口播转写 → 画面文字识别 → 分类(UI/字幕/口播) → 翻译为韩语
        </p>
        <input ref={fileRef} type="file" accept="video/*" />
        <div className="row">
          <input
            className="text"
            placeholder="项目名称（可选）"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
          <select value={targetLang} onChange={(e) => setTargetLang(e.target.value)}>
            <option value="ko">韩语</option>
            <option value="ja">日语</option>
            <option value="en">英语</option>
            <option value="vi">越南语</option>
            <option value="id">印尼语</option>
          </select>
          <button className="primary" disabled={uploading} onClick={onUpload}>
            {uploading ? "上传中…" : "上传并处理"}
          </button>
        </div>
        {err && <div className="error">{err}</div>}
      </section>

      <section className="card">
        <h2>项目列表</h2>
        {projects.length === 0 && <p className="muted">还没有项目。</p>}
        <ul className="proj-list">
          {projects.map((p) => (
            <li key={p.id}>
              <Link to={`/project/${p.id}`} className="proj-name">
                {p.name}
              </Link>
              <span className={`badge st-${p.status}`}>
                {STATUS_LABEL[p.status] || p.status}
                {(p.status === "processing" || p.status === "generating") &&
                  ` ${p.progress}%`}
              </span>
              <span className="muted">{p.stage}</span>
              <button
                className="link-btn"
                onClick={async () => {
                  if (confirm("删除该项目？")) {
                    await api.deleteProject(p.id);
                    refresh();
                  }
                }}
              >
                删除
              </button>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
