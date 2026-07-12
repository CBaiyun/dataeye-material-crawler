import { useEffect, useMemo, useRef, useState } from "react";
import { useParams } from "react-router-dom";
import {
  api,
  FontOption,
  ProjectDetail,
  Segment,
  SegType,
  VoiceEngineOption,
} from "../api";

const TYPE_LABEL: Record<SegType, string> = {
  voiceover: "口播",
  subtitle: "字幕",
  ui: "UI",
};
const TYPE_ORDER: SegType[] = ["voiceover", "subtitle", "ui"];

// 去字（VSR inpaint）算法选项，按次生成时可覆盖后端默认值。
const INPAINT_MODES: { value: string; label: string }[] = [
  { value: "lama", label: "LAMA（静态/花字，最干净）" },
  { value: "sttn-auto", label: "STTN自动（真人字幕，快）" },
  { value: "sttn-det", label: "STTN检测" },
  { value: "propainter", label: "ProPainter（剧烈运动，最强但慢）" },
  { value: "opencv", label: "OpenCV（最快最糙）" },
];
const INPAINT_MODE_KEY = "inpaint_mode";
// 译文字体（OVERLAY_FONT_PATH）按次选择，记住上次选择。
const OVERLAY_FONT_KEY = "overlay_font";
const OVERLAY_STYLE_KEY = "overlay_style";
const OVERLAY_STYLES: { value: string; label: string }[] = [
  { value: "fused", label: "融合（推荐）" },
  { value: "flat", label: "平面贴图" },
];
// 配音工具（GENERATE_MODE + TTS_PROVIDER 组合）按次选择，记住上次选择。
const VOICE_ENGINE_KEY = "voice_engine";

function fmt(t: number) {
  const m = Math.floor(t / 60);
  const s = (t % 60).toFixed(1).padStart(4, "0");
  return `${m}:${s}`;
}

// 三态复选框：全选时勾选，部分选中时显示 indeterminate
function TriCheckbox({
  checked,
  indeterminate,
  onChange,
}: {
  checked: boolean;
  indeterminate: boolean;
  onChange: () => void;
}) {
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (ref.current) ref.current.indeterminate = !checked && indeterminate;
  }, [checked, indeterminate]);
  return <input ref={ref} type="checkbox" checked={checked} onChange={onChange} />;
}

export default function EditorPage() {
  const { id = "" } = useParams();
  const [project, setProject] = useState<ProjectDetail | null>(null);
  const [segments, setSegments] = useState<Segment[]>([]);
  const [busy, setBusy] = useState(false);
  const [inpaintMode, setInpaintMode] = useState<string>(
    () => localStorage.getItem(INPAINT_MODE_KEY) || "lama"
  );
  const [fonts, setFonts] = useState<FontOption[]>([]);
  const [overlayFont, setOverlayFont] = useState<string>(
    () => localStorage.getItem(OVERLAY_FONT_KEY) || ""
  );
  const [overlayStyle, setOverlayStyle] = useState<string>(
    () => localStorage.getItem(OVERLAY_STYLE_KEY) || "fused"
  );
  const [voiceEngines, setVoiceEngines] = useState<VoiceEngineOption[]>([]);
  const [voiceEngine, setVoiceEngine] = useState<string>(
    () => localStorage.getItem(VOICE_ENGINE_KEY) || ""
  );
  const videoRef = useRef<HTMLVideoElement>(null);

  const load = async () => {
    const p = await api.getProject(id);
    setProject(p);
    setSegments((prev) => {
      // 处理中尚无片段时直接用服务端；已加载后保留本地编辑，仅在数量变化时同步
      if (prev.length === 0 || prev.length !== p.segments.length) return p.segments;
      return prev;
    });
  };

  useEffect(() => {
    load();
  }, [id]);

  // 加载可选译文字体；无已保存选择时默认第一项（即配置的默认字体）。
  useEffect(() => {
    api
      .listFonts()
      .then(({ fonts }) => {
        setFonts(fonts);
        setOverlayFont((prev) => {
          if (prev && fonts.some((f) => f.path === prev)) return prev;
          return fonts[0]?.path || "";
        });
      })
      .catch(() => {});
  }, []);

  // 加载可选配音工具；无已保存选择时默认第一项（即 .env 的 GENERATE_MODE/TTS_PROVIDER 组合）。
  useEffect(() => {
    api
      .listVoiceEngines()
      .then(({ voice_engines }) => {
        setVoiceEngines(voice_engines);
        setVoiceEngine((prev) => {
          if (prev && voice_engines.some((e) => e.value === prev)) return prev;
          return voice_engines[0]?.value || "";
        });
      })
      .catch(() => {});
  }, []);

  // 处理/生成中轮询
  useEffect(() => {
    if (!project) return;
    if (project.status === "processing" || project.status === "generating") {
      const t = setInterval(load, 2500);
      return () => clearInterval(t);
    }
  }, [project?.status]);

  const grouped = useMemo(() => {
    const g: Record<SegType, Segment[]> = { voiceover: [], subtitle: [], ui: [] };
    for (const s of segments) g[s.type]?.push(s);
    for (const k of TYPE_ORDER) g[k].sort((a, b) => a.start - b.start);
    return g;
  }, [segments]);

  const reviewedCount = segments.filter((s) => s.status === "reviewed" || s.skip).length;

  const seek = (t: number) => {
    const v = videoRef.current;
    if (v) {
      v.currentTime = t;
      v.play().catch(() => {});
    }
  };

  const patchLocal = (sid: string, patch: Partial<Segment>) =>
    setSegments((arr) => arr.map((s) => (s.id === sid ? { ...s, ...patch } : s)));

  const save = (sid: string, patch: Partial<Segment>) => {
    patchLocal(sid, patch);
    api.updateSegment(id, sid, patch as any).catch(() => {});
  };

  // 批量更新：先乐观更新本地状态，再并发 PATCH，完成后回读对齐
  const bulkSave = (targets: Segment[], patch: Partial<Segment>) => {
    if (targets.length === 0) return;
    const ids = new Set(targets.map((s) => s.id));
    setSegments((arr) => arr.map((s) => (ids.has(s.id) ? { ...s, ...patch } : s)));
    Promise.all(targets.map((s) => api.updateSegment(id, s.id, patch as any)))
      .then(() => load())
      .catch(() => {});
  };

  const onGenerate = async () => {
    setBusy(true);
    try {
      await api.generate(
        id,
        inpaintMode,
        overlayFont || undefined,
        voiceEngine || undefined,
        overlayStyle || undefined
      );
      await load();
    } finally {
      setBusy(false);
    }
  };

  const onCancel = async () => {
    setBusy(true);
    try {
      await api.cancel(id);
      await load();
    } catch {
      // 状态已变化（如刚好完成）时静默刷新即可
      await load();
    } finally {
      setBusy(false);
    }
  };

  if (!project) return <div className="card">加载中…</div>;

  const processing = project.status === "processing";
  const generating = project.status === "generating";

  return (
    <div className="editor">
      <div className="editor-left">
        <video ref={videoRef} controls src={api.videoUrl(id)} className="player" />
        <div className="card">
          <h3>{project.name}</h3>
          <div className="status-line">
            <span className={`badge st-${project.status}`}>{project.status}</span>
            <span className="muted">{project.stage}</span>
          </div>
          {(processing || generating) && (
            <div className="progress">
              <div className="bar" style={{ width: `${project.progress}%` }} />
            </div>
          )}
          {project.error && <div className="error">{project.error}</div>}

          <div className="actions">
            {voiceEngines.length > 0 && (
              <label className="chk" title="口播配音方式（覆盖默认 GENERATE_MODE / TTS_PROVIDER）">
                配音工具
                <select
                  value={voiceEngine}
                  disabled={busy || processing || generating}
                  onChange={(e) => {
                    setVoiceEngine(e.target.value);
                    localStorage.setItem(VOICE_ENGINE_KEY, e.target.value);
                  }}
                >
                  {voiceEngines.map((e) => (
                    <option key={e.value} value={e.value} disabled={!e.available}>
                      {e.label}
                      {e.available ? "" : "（未配置 Key）"}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <label className="chk" title="画面去字（抹除原文）所用算法">
              去字算法
              <select
                value={inpaintMode}
                disabled={busy || processing || generating}
                onChange={(e) => {
                  setInpaintMode(e.target.value);
                  localStorage.setItem(INPAINT_MODE_KEY, e.target.value);
                }}
              >
                {INPAINT_MODES.map((m) => (
                  <option key={m.value} value={m.value}>
                    {m.label}
                  </option>
                ))}
              </select>
            </label>
            {fonts.length > 0 && (
              <label className="chk" title="译文贴图所用字体（韩文可显示）">
                译文字体
                <select
                  value={overlayFont}
                  disabled={busy || processing || generating}
                  onChange={(e) => {
                    setOverlayFont(e.target.value);
                    localStorage.setItem(OVERLAY_FONT_KEY, e.target.value);
                  }}
                >
                  {fonts.map((f) => (
                    <option key={f.path} value={f.path}>
                      {f.label}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <label className="chk" title="贴图与画面融合方式（Phase 2）">
              贴图风格
              <select
                value={overlayStyle}
                disabled={busy || processing || generating}
                onChange={(e) => {
                  setOverlayStyle(e.target.value);
                  localStorage.setItem(OVERLAY_STYLE_KEY, e.target.value);
                }}
              >
                {OVERLAY_STYLES.map((s) => (
                  <option key={s.value} value={s.value}>
                    {s.label}
                  </option>
                ))}
              </select>
            </label>
            <button
              className="primary"
              disabled={busy || processing || generating || segments.length === 0}
              onClick={onGenerate}
            >
              {generating ? "生成中…" : "生成本地化视频"}
            </button>
            {(processing || generating) && (
              <button className="danger" disabled={busy} onClick={onCancel}>
                {generating ? "终止生成" : "终止处理"}
              </button>
            )}
            {project.output_ready && project.status === "done" && (
              <a className="btn" href={api.downloadUrl(id)}>
                ⬇ 下载成品
              </a>
            )}
          </div>
          {segments.length > 0 && (
            <div className="review-progress">
              <p className="muted">
                校对进度：{reviewedCount}/{segments.length}
              </p>
              <button
                className="btn small"
                onClick={() =>
                  bulkSave(segments, {
                    status: segments.every((s) => s.status === "reviewed")
                      ? "auto"
                      : "reviewed",
                  })
                }
              >
                {segments.length > 0 && segments.every((s) => s.status === "reviewed")
                  ? "全部取消校对"
                  : "全部已校对"}
              </button>
            </div>
          )}
          {project.output_ready && project.status === "done" && (
            <video controls src={api.downloadUrl(id)} className="player out" />
          )}
        </div>
      </div>

      <div className="editor-right">
        {processing && <div className="card">正在处理视频，请稍候…（{project.progress}%）</div>}
        {TYPE_ORDER.map((type) => {
          const list = grouped[type];
          const allReviewed = list.length > 0 && list.every((s) => s.status === "reviewed");
          const someReviewed = list.some((s) => s.status === "reviewed");
          const allSkipped = list.length > 0 && list.every((s) => s.skip);
          const someSkipped = list.some((s) => s.skip);
          return (
          <div className="card group" key={type}>
            <h3>
              {TYPE_LABEL[type]}
              <span className="count">{list.length}</span>
              {list.length > 0 && (
                <span className="bulk">
                  <label className="chk">
                    <TriCheckbox
                      checked={allReviewed}
                      indeterminate={someReviewed}
                      onChange={() =>
                        bulkSave(list, { status: allReviewed ? "auto" : "reviewed" })
                      }
                    />
                    {allReviewed ? "全部取消校对" : "全选已校对"}
                  </label>
                  <label className="chk">
                    <TriCheckbox
                      checked={allSkipped}
                      indeterminate={someSkipped}
                      onChange={() => bulkSave(list, { skip: !allSkipped })}
                    />
                    {allSkipped ? "全部取消跳过" : "全选跳过"}
                  </label>
                </span>
              )}
            </h3>
            {list.length === 0 && <p className="muted">无</p>}
            {list.map((s) => (
              <div className={`seg ${s.skip ? "skipped" : ""}`} key={s.id}>
                <div className="seg-head">
                  <button className="time" onClick={() => seek(s.start)}>
                    ▶ {fmt(s.start)} – {fmt(s.end)}
                  </button>
                  <div className="seg-tools">
                    <select
                      value={s.type}
                      onChange={(e) => save(s.id, { type: e.target.value as SegType })}
                    >
                      {TYPE_ORDER.map((t) => (
                        <option key={t} value={t}>
                          {TYPE_LABEL[t]}
                        </option>
                      ))}
                    </select>
                    <label className="chk">
                      <input
                        type="checkbox"
                        checked={s.skip}
                        onChange={(e) => save(s.id, { skip: e.target.checked })}
                      />
                      跳过
                    </label>
                    <label className="chk">
                      <input
                        type="checkbox"
                        checked={s.status === "reviewed"}
                        onChange={(e) =>
                          save(s.id, { status: e.target.checked ? "reviewed" : "auto" })
                        }
                      />
                      已校对
                    </label>
                  </div>
                </div>
                <div className="seg-text">
                  <div className="src">{s.source_text}</div>
                  <textarea
                    className="tgt"
                    value={s.target_text}
                    placeholder="译文"
                    onChange={(e) => patchLocal(s.id, { target_text: e.target.value })}
                    onBlur={(e) => save(s.id, { target_text: e.target.value })}
                  />
                </div>
              </div>
            ))}
          </div>
          );
        })}
      </div>
    </div>
  );
}
