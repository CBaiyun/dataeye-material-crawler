export type SegType = "voiceover" | "subtitle" | "ui";

export interface Segment {
  id: string;
  type: SegType;
  source_text: string;
  target_text: string;
  start: number;
  end: number;
  bbox: number[] | null;
  style: Record<string, unknown> | null;
  status: string;
  skip: boolean;
  has_tts: boolean;
}

export interface Project {
  id: string;
  name: string;
  status: string;
  stage: string;
  progress: number;
  error: string;
  duration: number;
  source_lang: string;
  target_lang: string;
  output_ready: boolean;
}

export interface ProjectDetail extends Project {
  segments: Segment[];
}

export interface FontOption {
  label: string;
  path: string;
}

export interface VoiceEngineOption {
  value: string;
  label: string;
  available: boolean;
}

async function json<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const detail = await res.json().catch(() => ({}));
    throw new Error((detail as any).detail || `请求失败 ${res.status}`);
  }
  return res.json();
}

export const api = {
  listProjects: () => fetch("/api/projects").then((r) => json<Project[]>(r)),

  getProject: (id: string) =>
    fetch(`/api/projects/${id}`).then((r) => json<ProjectDetail>(r)),

  createProject: (file: File, name: string, targetLang: string) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("name", name);
    fd.append("target_lang", targetLang);
    return fetch("/api/projects", { method: "POST", body: fd }).then((r) =>
      json<Project>(r)
    );
  },

  updateSegment: (
    pid: string,
    sid: string,
    patch: Partial<Pick<Segment, "target_text" | "type" | "skip" | "status">>
  ) =>
    fetch(`/api/projects/${pid}/segments/${sid}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    }).then((r) => json<{ ok: boolean }>(r)),

  listFonts: () =>
    fetch("/api/fonts").then((r) => json<{ fonts: FontOption[] }>(r)),

  listVoiceEngines: () =>
    fetch("/api/voice-engines").then((r) =>
      json<{ voice_engines: VoiceEngineOption[] }>(r)
    ),

  generate: (
    id: string,
    inpaintMode?: string,
    overlayFont?: string,
    voiceEngine?: string,
    overlayStyle?: string
  ) => {
    const payload: Record<string, string> = {};
    if (inpaintMode) payload.inpaint_mode = inpaintMode;
    if (overlayFont) payload.overlay_font = overlayFont;
    if (voiceEngine) payload.voice_engine = voiceEngine;
    if (overlayStyle) payload.overlay_style = overlayStyle;
    const hasBody = Object.keys(payload).length > 0;
    return fetch(`/api/projects/${id}/generate`, {
      method: "POST",
      ...(hasBody
        ? {
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
          }
        : {}),
    }).then((r) => json<Project>(r));
  },

  cancel: (id: string) =>
    fetch(`/api/projects/${id}/cancel`, { method: "POST" }).then((r) =>
      json<Project>(r)
    ),

  deleteProject: (id: string) =>
    fetch(`/api/projects/${id}`, { method: "DELETE" }).then((r) =>
      json<{ ok: boolean }>(r)
    ),

  videoUrl: (id: string) => `/api/projects/${id}/video`,
  downloadUrl: (id: string) => `/api/projects/${id}/download`,
};
