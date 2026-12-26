import axios from "axios";

export const TOKEN_KEY = "acadguard_token";

let onUnauthorizedCallback = null;

export function setUnauthorizedHandler(fn) {
  onUnauthorizedCallback = fn;
}

const http = axios.create({
  baseURL: "/api",
});

http.interceptors.request.use((config) => {
  const token = localStorage.getItem(TOKEN_KEY);
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

http.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error?.response?.status;
    if (status === 401 && onUnauthorizedCallback) {
      onUnauthorizedCallback();
    }
    const detail =
      error?.response?.data?.detail || error?.message || "Request failed";
    const err = new Error(detail);
    err.status = status;
    err.code = error?.response?.data?.code;
    return Promise.reject(err);
  }
);

export const api = {
  // System & Cohort
  health: () => http.get("/health").then((r) => r.data),
  detectCohort: (regdNo) =>
    http
      .get("/cohort/detect", { params: { regd_no: regdNo } })
      .then((r) => r.data),

  // Auth & Profile
  signup: (payload) => http.post("/auth/signup", payload).then((r) => r.data),
  login: (payload) => http.post("/auth/login", payload).then((r) => r.data),
  getMe: () => http.get("/auth/me").then((r) => r.data),
  updateProfile: (payload) =>
    http.put("/auth/profile", payload).then((r) => r.data),

  // Chat Sessions
  createSession: (payload) =>
    http.post("/chat/sessions", payload).then((r) => r.data),
  listSessions: () => http.get("/chat/sessions").then((r) => r.data),
  getSession: (id) => http.get(`/chat/sessions/${id}`).then((r) => r.data),
  deleteSession: (id) => http.delete(`/chat/sessions/${id}`).then((r) => r.data),

  // Private Student Document Uploads
  uploadUserFile: (file, sessionId) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("session_id", String(sessionId));
    return http
      .post("/files/upload", fd, {
        headers: { "Content-Type": "multipart/form-data" },
      })
      .then((r) => r.data);
  },
  listUserFiles: (sessionId = null) =>
    http
      .get("/files", { params: sessionId ? { session_id: sessionId } : {} })
      .then((r) => r.data),
  deleteUserFile: (fileId) =>
    http.delete(`/files/${fileId}`).then((r) => r.data),

  // Offline PDF & Image Generation
  generatePdf: (payload) =>
    http.post("/generate/pdf", payload).then((r) => r.data),
  generateImage: (payload) =>
    http.post("/generate/image", payload).then((r) => r.data),
  fetchGeneratedBlob: (artifactId) =>
    http
      .get(`/generate/download/${artifactId}`, { responseType: "blob" })
      .then((r) => r.data),

  // Two-Gate RAG Chat
  chat: (payload) => http.post("/chat", payload).then((r) => r.data),

  streamChat: async (payload, { onStatus, onToken, onDone, onError, signal } = {}) => {
    const token = localStorage.getItem(TOKEN_KEY);
    const resp = await fetch("/api/chat/stream", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify(payload),
      signal,
    });

    if (resp.status === 401 && onUnauthorizedCallback) {
      onUnauthorizedCallback();
      throw new Error("Unauthorized");
    }
    if (!resp.ok) {
      const errBody = await resp.json().catch(() => ({}));
      throw new Error(errBody.detail || `Stream failed (${resp.status})`);
    }

    const reader = resp.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    try {
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop() || "";

        for (const line of lines) {
          if (!line.startsWith("data: ")) continue;
          let evt;
          try {
            evt = JSON.parse(line.slice(6));
          } catch {
            continue;
          }
          if (evt.type === "status" && onStatus) {
            onStatus(evt.message);
          } else if (evt.type === "token" && onToken) {
            onToken(evt.content);
          } else if (evt.type === "done" && onDone) {
            onDone(evt);
          }
        }
      }
    } catch (err) {
      if (onError) onError(err);
      throw err;
    }
  },

  // Admin Documents & Supersessions
  uploadDocument: (formData) =>
    http
      .post("/admin/documents", formData, {
        headers: { "Content-Type": "multipart/form-data" },
      })
      .then((r) => r.data),
  listDocuments: () => http.get("/admin/documents").then((r) => r.data),
  deleteDocument: (id) =>
    http.delete(`/admin/documents/${id}`).then((r) => r.data),
  getSupersessions: () => http.get("/admin/supersessions").then((r) => r.data),
  addSupersession: (payload) =>
    http.post("/admin/supersessions", payload).then((r) => r.data),
  deleteSupersession: (source, target) =>
    http
      .delete("/admin/supersessions", { params: { source, target } })
      .then((r) => r.data),
  getAdminFaqs: (params = {}) =>
    http.get("/admin/faq", { params }).then((r) => r.data),
  createAdminFaq: (payload) =>
    http.post("/admin/faq", payload).then((r) => r.data),
  updateAdminFaq: (faqId, payload) =>
    http.put(`/admin/faq/${faqId}`, payload).then((r) => r.data),

  // Staff & HOD
  staffChat: (payload) =>
    http.post("/staff/chat", payload).then((r) => r.data),
  staffRegulations: () =>
    http.get("/staff/regulations").then((r) => r.data),
  staffDocuments: (regulation = null) =>
    http
      .get("/staff/documents", {
        params: regulation ? { regulation } : {},
      })
      .then((r) => r.data),
  staffSupersessions: (regulation = null) =>
    http
      .get("/staff/supersessions", {
        params: regulation ? { regulation } : {},
      })
      .then((r) => r.data),
  staffStudentLookup: (regdNo) =>
    http
      .get("/staff/student-lookup", { params: { regd_no: regdNo } })
      .then((r) => r.data),
  staffAnalytics: () =>
    http.get("/staff/analytics").then((r) => r.data),
  staffQueryLog: ({ limit = 50, regulation = null } = {}) =>
    http
      .get("/staff/query-log", {
        params: {
          limit,
          ...(regulation ? { regulation } : {}),
        },
      })
      .then((r) => r.data),

  // Phase 7: Placement Coach
  placementRoles: () => http.get("/placement/roles").then((r) => r.data),
  placementRoadmap: (roleId, weeks = 8) =>
    http
      .get("/placement/roadmap", { params: { role_id: roleId, weeks } })
      .then((r) => r.data),
  placementRoadmapPdf: (roleId, weeks = 8) =>
    http
      .post("/placement/roadmap/pdf", { role_id: roleId, weeks })
      .then((r) => r.data),
  placementAptitudeQuestion: (topic = "mixed") =>
    http
      .post("/placement/aptitude/question", { topic })
      .then((r) => r.data),
  placementAptitudeCheck: (questionId, selectedOption) =>
    http
      .post("/placement/aptitude/check", {
        question_id: questionId,
        selected_option: selectedOption,
      })
      .then((r) => r.data),
  placementInterviewStart: (roleId) =>
    http.post("/placement/interview/start", { role_id: roleId }).then((r) => r.data),
  placementInterviewAnswer: (interviewId, answer) =>
    http
      .post("/placement/interview/answer", { interview_id: interviewId, answer })
      .then((r) => r.data),
  placementResumeReview: (fileId, roleId) =>
    http
      .post("/placement/resume/review", { file_id: fileId, role_id: roleId })
      .then((r) => r.data),
  submitFeedback: (payload) =>
    http.post("/chat/feedback", payload).then((r) => r.data),
};
