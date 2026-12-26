import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { FileCheck2, GitBranch, MessageSquare, Trash2, Upload } from "lucide-react";
import { api } from "../api/client";
import { SupersessionGraphPanel } from "../components/three/ThreePanels";

const PRESET_REGULATIONS = ["R16", "R19", "R20", "R23", "R26"];
const KNOWN_CLAUSES = [
  "R23_SEC_6_2",
  "R23_SEC_6_4",
  "R23_SEC_4_3",
  "R23_SEC_5_2",
  "R23_SEC_7_1",
  "R26_SEC_2_1",
  "R26_SEC_3_4",
  "R26_SEC_4_2",
  "R26_SEC_6_2",
  "R20_SEC_3_2",
  "R20_SEC_4_1",
  "R20_SEC_5_1",
  "R20_SEC_6_2",
];

export default function AdminDashboard() {
  const [documents, setDocuments] = useState([]);
  const [graph, setGraph] = useState({ nodes: {}, edges: [] });
  const [statusMsg, setStatusMsg] = useState("");
  const [errorMsg, setErrorMsg] = useState("");

  // Upload form
  const [pdfFile, setPdfFile] = useState(null);
  const [regChoice, setRegChoice] = useState("R23");
  const [customReg, setCustomReg] = useState("");
  const [docType, setDocType] = useState("circular");
  const [title, setTitle] = useState("");
  const [docId, setDocId] = useState("");
  const [uploading, setUploading] = useState(false);

  // Supersession manager form
  const [sourceCircular, setSourceCircular] = useState("");
  const [targetClause, setTargetClause] = useState("R23_SEC_6_2");
  const [edgeReg, setEdgeReg] = useState("R23");
  const [edgeReason, setEdgeReason] = useState("");
  const [effectiveDate, setEffectiveDate] = useState("2026-12-01");
  const [savingEdge, setSavingEdge] = useState(false);

  // Verified FAQ review state
  const [faqs, setFaqs] = useState([]);
  const [faqStatusFilter, setFaqStatusFilter] = useState("all");
  const [editingFaqId, setEditingFaqId] = useState(null);
  const [editFaqQ, setEditFaqQ] = useState("");
  const [editFaqAns, setEditFaqAns] = useState("");

  const loadAll = async () => {
    try {
      const [docs, sup, faqRows] = await Promise.all([
        api.listDocuments(),
        api.getSupersessions(),
        api.getAdminFaqs(),
      ]);
      setDocuments(docs);
      setGraph(sup);
      setFaqs(Array.isArray(faqRows) ? faqRows : []);
    } catch (err) {
      setErrorMsg(err.message || "Failed to load admin data.");
    }
  };

  const handleFaqAction = async (faqId, action) => {
    setErrorMsg("");
    setStatusMsg("");
    try {
      const payload =
        action === "edit"
          ? { action: "edit", question: editFaqQ, answer: editFaqAns }
          : { action };
      await api.updateAdminFaq(faqId, payload);
      setEditingFaqId(null);
      setStatusMsg(`FAQ ${faqId} updated (${action}).`);
      await loadAll();
    } catch (err) {
      setErrorMsg(err.message || `Failed to ${action} FAQ.`);
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const handleUpload = async (e) => {
    e.preventDefault();
    setErrorMsg("");
    setStatusMsg("");

    const finalReg =
      regChoice === "CUSTOM" ? customReg.trim().toUpperCase() : regChoice;
    if (!finalReg) {
      setErrorMsg("Please enter a regulation code (e.g., R29).");
      return;
    }
    if (!pdfFile) {
      setErrorMsg("Please choose a PDF file to upload.");
      return;
    }

    setUploading(true);
    try {
      const fd = new FormData();
      fd.append("file", pdfFile);
      fd.append("regulation", finalReg);
      fd.append("doc_type", docType);
      fd.append("title", title.trim());
      if (docId.trim()) {
        fd.append("doc_id", docId.trim().toUpperCase());
      }

      const created = await api.uploadDocument(fd);
      setStatusMsg(
        `Uploaded ${created.doc_id} (${created.chunk_count} chunks) under ${created.regulation}.`
      );
      setTitle("");
      setDocId("");
      setPdfFile(null);
      await loadAll();
    } catch (err) {
      setErrorMsg(err.message || "PDF upload failed.");
    } finally {
      setUploading(false);
    }
  };

  const handleDeleteDoc = async (id, docCode) => {
    setErrorMsg("");
    setStatusMsg("");
    try {
      await api.deleteDocument(id);
      setStatusMsg(`Deleted ${docCode} from disk, database, and ChromaDB.`);
      await loadAll();
    } catch (err) {
      setErrorMsg(err.message || "Failed to delete document.");
    }
  };

  const handleAddSupersession = async (e) => {
    e.preventDefault();
    setErrorMsg("");
    setStatusMsg("");
    setSavingEdge(true);
    try {
      await api.addSupersession({
        source_clause_id: sourceCircular.trim(),
        target_clause_id: targetClause.trim(),
        regulation: edgeReg.trim().toUpperCase(),
        source_title: sourceCircular.trim(),
        reason: edgeReason.trim(),
        effective_date: effectiveDate,
      });
      setStatusMsg(
        `Added supersession: ${sourceCircular.trim()} --SUPERSEDES--> ${targetClause.trim()}`
      );
      setEdgeReason("");
      await loadAll();
    } catch (err) {
      setErrorMsg(err.message || "Failed to add supersession.");
    } finally {
      setSavingEdge(false);
    }
  };

  const handleRemoveEdge = async (source, target) => {
    setErrorMsg("");
    setStatusMsg("");
    try {
      await api.deleteSupersession(source, target);
      setStatusMsg(`Removed supersession ${source} -> ${target}.`);
      await loadAll();
    } catch (err) {
      setErrorMsg(err.message || "Failed to remove supersession.");
    }
  };

  const circularOptions = documents
    .filter((d) => d.doc_type === "circular")
    .map((d) => d.doc_id);

  return (
    <main className="mx-auto max-w-6xl space-y-6 px-4 py-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-2xl font-bold text-ink-primary">
            Exam Branch Admin Console
          </h1>
          <p className="text-xs text-ink-secondary">
            Upload regulation PDFs (including R29+), manage indexed chunks, and
            configure Gate 2 supersession edges.
          </p>
        </div>
        <Link
          to="/staff"
          className="inline-flex items-center gap-1.5 rounded-lg bg-primary-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-primary-700"
        >
          <MessageSquare className="h-4 w-4" />
          Open Staff Chat
        </Link>
      </div>

      {statusMsg && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs font-medium text-emerald-800">
          {statusMsg}
        </div>
      )}
      {errorMsg && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-2.5 text-xs font-medium text-red-700">
          {errorMsg}
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        {/* Upload PDF Form */}
        <section className="rounded-xl border border-surface-border bg-surface-card p-5 shadow-sm">
          <div className="flex items-center gap-2 text-primary-700">
            <Upload className="h-5 w-5" />
            <h2 className="text-base font-bold text-ink-primary">
              Upload Regulation / Circular PDF
            </h2>
          </div>

          <form onSubmit={handleUpload} className="mt-4 space-y-3 text-xs">
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label className="font-semibold text-ink-secondary">
                  Regulation
                </label>
                <select
                  value={regChoice}
                  onChange={(e) => setRegChoice(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-surface-border bg-white px-3 py-2 focus:border-primary-500 focus:outline-none"
                >
                  {PRESET_REGULATIONS.map((r) => (
                    <option key={r} value={r}>
                      {r}
                    </option>
                  ))}
                  <option value="CUSTOM">Custom (R29+)</option>
                </select>
              </div>

              {regChoice === "CUSTOM" ? (
                <div>
                  <label className="font-semibold text-ink-secondary">
                    Custom Regulation (e.g. R29)
                  </label>
                  <input
                    type="text"
                    required
                    value={customReg}
                    onChange={(e) => setCustomReg(e.target.value.toUpperCase())}
                    placeholder="R29"
                    className="mt-1 w-full rounded-lg border border-surface-border px-3 py-2 uppercase focus:border-primary-500 focus:outline-none"
                  />
                </div>
              ) : (
                <div>
                  <label className="font-semibold text-ink-secondary">
                    Document Type
                  </label>
                  <select
                    value={docType}
                    onChange={(e) => setDocType(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-surface-border bg-white px-3 py-2 focus:border-primary-500 focus:outline-none"
                  >
                    <option value="circular">Circular</option>
                    <option value="regulation">Regulation</option>
                  </select>
                </div>
              )}
            </div>

            {regChoice === "CUSTOM" && (
              <div>
                <label className="font-semibold text-ink-secondary">
                  Document Type
                </label>
                <select
                  value={docType}
                  onChange={(e) => setDocType(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-surface-border bg-white px-3 py-2 focus:border-primary-500 focus:outline-none"
                >
                  <option value="circular">Circular</option>
                  <option value="regulation">Regulation</option>
                </select>
              </div>
            )}

            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label className="font-semibold text-ink-secondary">
                  Document ID (Optional)
                </label>
                <input
                  type="text"
                  value={docId}
                  onChange={(e) => setDocId(e.target.value.toUpperCase())}
                  placeholder="e.g. CIRC_2026_09"
                  className="mt-1 w-full rounded-lg border border-surface-border px-3 py-2 font-mono uppercase focus:border-primary-500 focus:outline-none"
                />
              </div>
              <div>
                <label className="font-semibold text-ink-secondary">
                  Title
                </label>
                <input
                  type="text"
                  required
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="Circular title"
                  className="mt-1 w-full rounded-lg border border-surface-border px-3 py-2 focus:border-primary-500 focus:outline-none"
                />
              </div>
            </div>

            <div>
              <label className="font-semibold text-ink-secondary">
                PDF File
              </label>
              <input
                type="file"
                accept=".pdf"
                onChange={(e) => setPdfFile(e.target.files?.[0] || null)}
                className="mt-1 block w-full text-xs text-ink-secondary"
              />
            </div>

            <button
              type="submit"
              disabled={uploading}
              className="w-full rounded-lg bg-primary-600 py-2.5 text-xs font-semibold text-white hover:bg-primary-700 disabled:opacity-60"
            >
              {uploading ? "Uploading & Indexing..." : "Upload & Ingest PDF"}
            </button>
          </form>
        </section>

        {/* Supersession Manager */}
        <section className="rounded-xl border border-surface-border bg-surface-card p-5 shadow-sm">
          <div className="flex items-center gap-2 text-accent-700">
            <GitBranch className="h-5 w-5" />
            <h2 className="text-base font-bold text-ink-primary">
              Gate 2 Supersession Manager
            </h2>
          </div>

          <form onSubmit={handleAddSupersession} className="mt-4 space-y-3 text-xs">
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label className="font-semibold text-ink-secondary">
                  Circular ID (Source)
                </label>
                <input
                  type="text"
                  list="circular-options"
                  required
                  value={sourceCircular}
                  onChange={(e) => setSourceCircular(e.target.value.toUpperCase())}
                  placeholder="e.g. CIRC_2025_04"
                  className="mt-1 w-full rounded-lg border border-surface-border px-3 py-2 font-mono uppercase focus:border-primary-500 focus:outline-none"
                />
                <datalist id="circular-options">
                  {circularOptions.map((c) => (
                    <option key={c} value={c} />
                  ))}
                </datalist>
              </div>

              <div>
                <label className="font-semibold text-ink-secondary">
                  Superseded Clause (Target)
                </label>
                <input
                  type="text"
                  list="clause-options"
                  required
                  value={targetClause}
                  onChange={(e) => setTargetClause(e.target.value.toUpperCase())}
                  placeholder="e.g. R23_SEC_6_2"
                  className="mt-1 w-full rounded-lg border border-surface-border px-3 py-2 font-mono uppercase focus:border-primary-500 focus:outline-none"
                />
                <datalist id="clause-options">
                  {KNOWN_CLAUSES.map((c) => (
                    <option key={c} value={c} />
                  ))}
                </datalist>
              </div>
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label className="font-semibold text-ink-secondary">
                  Regulation
                </label>
                <input
                  type="text"
                  required
                  value={edgeReg}
                  onChange={(e) => setEdgeReg(e.target.value.toUpperCase())}
                  className="mt-1 w-full rounded-lg border border-surface-border px-3 py-2 uppercase focus:border-primary-500 focus:outline-none"
                />
              </div>
              <div>
                <label className="font-semibold text-ink-secondary">
                  Effective Date
                </label>
                <input
                  type="date"
                  required
                  value={effectiveDate}
                  onChange={(e) => setEffectiveDate(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-surface-border px-3 py-2 focus:border-primary-500 focus:outline-none"
                />
              </div>
            </div>

            <div>
              <label className="font-semibold text-ink-secondary">Reason</label>
              <input
                type="text"
                required
                value={edgeReason}
                onChange={(e) => setEdgeReason(e.target.value)}
                placeholder="Explain what rule changed"
                className="mt-1 w-full rounded-lg border border-surface-border px-3 py-2 focus:border-primary-500 focus:outline-none"
              />
            </div>

            <button
              type="submit"
              disabled={savingEdge}
              className="w-full rounded-lg bg-accent-600 py-2.5 text-xs font-semibold text-white hover:bg-accent-700 disabled:opacity-60"
            >
              {savingEdge ? "Saving Edge..." : "Add Supersession Edge"}
            </button>
          </form>

          {/* 3D / Accessible Supersession Graph */}
          <div className="mt-5">
            <SupersessionGraphPanel
              nodes={graph.nodes || {}}
              edges={graph.edges || []}
            />
          </div>

          {/* Edge List Preview */}
          <div className="mt-5 space-y-2">
            <p className="text-[11px] font-bold uppercase tracking-wider text-ink-muted">
              Active Edges ({graph.edges?.length || 0})
            </p>
            {(graph.edges || []).map((edge, idx) => (
              <div
                key={`${edge.source}_${edge.target}_${idx}`}
                className="flex items-start justify-between gap-2 rounded-lg border border-surface-border bg-surface-subtle/60 p-2.5 text-xs"
              >
                <div>
                  <div className="flex flex-wrap items-center gap-1.5 font-mono font-bold">
                    <span className="rounded bg-emerald-100 px-1.5 py-0.5 text-emerald-800">
                      {edge.source}
                    </span>
                    <span className="text-ink-muted">--SUPERSEDES--&gt;</span>
                    <span className="rounded bg-red-100 px-1.5 py-0.5 text-red-800 line-through">
                      {edge.target}
                    </span>
                    {edge.synthetic && (
                      <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-bold uppercase text-amber-800">
                        DEMO
                      </span>
                    )}
                  </div>
                  <p className="mt-1 text-ink-secondary">{edge.reason}</p>
                </div>
                <button
                  type="button"
                  onClick={() => handleRemoveEdge(edge.source, edge.target)}
                  className="rounded p-1 text-ink-muted hover:bg-red-50 hover:text-red-600"
                  aria-label="Remove supersession edge"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
          </div>
        </section>
      </div>

      {/* Documents Table */}
      <section className="rounded-xl border border-surface-border bg-surface-card p-5 shadow-sm">
        <div className="flex items-center gap-2 text-primary-700">
          <FileCheck2 className="h-5 w-5" />
          <h2 className="text-base font-bold text-ink-primary">
            Ingested Documents ({documents.length})
          </h2>
        </div>

        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-surface-border text-ink-muted">
                <th className="py-2 pr-3">Doc ID</th>
                <th className="py-2 pr-3">Regulation</th>
                <th className="py-2 pr-3">Type</th>
                <th className="py-2 pr-3">Title</th>
                <th className="py-2 pr-3">Chunks</th>
                <th className="py-2">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-surface-border">
              {documents.map((doc) => (
                <tr key={doc.id}>
                  <td className="py-2 pr-3 font-mono font-semibold text-ink-primary">
                    {doc.doc_id}
                  </td>
                  <td className="py-2 pr-3">
                    <span className="rounded bg-primary-50 px-1.5 py-0.5 font-semibold text-primary-700">
                      {doc.regulation}
                    </span>
                  </td>
                  <td className="py-2 pr-3 capitalize text-ink-secondary">
                    {doc.doc_type}
                  </td>
                  <td className="py-2 pr-3 text-ink-primary">{doc.title}</td>
                  <td className="py-2 pr-3 font-semibold text-ink-secondary">
                    {doc.chunk_count}
                  </td>
                  <td className="py-2">
                    <button
                      type="button"
                      onClick={() => handleDeleteDoc(doc.id, doc.doc_id)}
                      className="inline-flex items-center gap-1 rounded px-2 py-1 text-red-600 hover:bg-red-50"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                      Delete
                    </button>
                  </td>
                </tr>
              ))}
              {documents.length === 0 && (
                <tr>
                  <td colSpan={6} className="py-6 text-center text-ink-muted">
                    No uploaded documents recorded yet.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* Verified FAQ Review Panel */}
      <section className="mt-6 rounded-xl border border-surface-border bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-bold text-ink">Verified FAQ Review (Exam Branch)</h2>
            <p className="text-xs text-ink-muted">
              Only admin-approved entries show &ldquo;Verified by Exam Branch&rdquo;. Machine-checked entries show &ldquo;Checked against the regulation&rdquo;.
            </p>
          </div>
          <select
            value={faqStatusFilter}
            onChange={(e) => setFaqStatusFilter(e.target.value)}
            className="rounded-lg border border-surface-border px-3 py-1.5 text-xs"
          >
            <option value="all">All statuses ({faqs.length})</option>
            <option value="needs_review">Needs review</option>
            <option value="machine_checked">Machine checked</option>
            <option value="verified">Verified</option>
            <option value="draft">Draft</option>
            <option value="rejected">Rejected</option>
          </select>
        </div>

        <div className="mt-4 space-y-3">
          {faqs
            .filter((f) => faqStatusFilter === "all" || f.status === faqStatusFilter)
            .map((f) => (
              <div
                key={f.id}
                className="rounded-lg border border-surface-border bg-surface-subtle/40 p-3 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="font-mono font-bold text-ink">{f.id}</span>
                    <span className="rounded bg-primary-50 px-2 py-0.5 font-semibold text-primary-700">
                      {f.regulation}
                    </span>
                    <span
                      className={`rounded-full px-2 py-0.5 font-semibold ${
                        f.status === "verified"
                          ? "bg-emerald-100 text-emerald-800"
                          : f.status === "needs_review"
                          ? "bg-amber-100 text-amber-800"
                          : f.status === "rejected"
                          ? "bg-red-100 text-red-800"
                          : "bg-slate-100 text-slate-700"
                      }`}
                    >
                      {f.status}
                    </span>
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => handleFaqAction(f.id, "approve")}
                      className="rounded bg-emerald-600 px-2.5 py-1 font-semibold text-white hover:bg-emerald-700"
                    >
                      Approve
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setEditingFaqId(f.id);
                        setEditFaqQ(f.question);
                        setEditFaqAns(f.answer);
                      }}
                      className="rounded border border-surface-border bg-white px-2.5 py-1 font-semibold text-ink hover:bg-surface-subtle"
                    >
                      Edit
                    </button>
                    <button
                      type="button"
                      onClick={() => handleFaqAction(f.id, "reject")}
                      className="rounded bg-red-50 px-2.5 py-1 font-semibold text-red-700 hover:bg-red-100"
                    >
                      Reject
                    </button>
                  </div>
                </div>

                {editingFaqId === f.id ? (
                  <div className="mt-3 space-y-2">
                    <input
                      type="text"
                      value={editFaqQ}
                      onChange={(e) => setEditFaqQ(e.target.value)}
                      className="w-full rounded border border-surface-border px-2.5 py-1.5 text-xs"
                    />
                    <textarea
                      rows={3}
                      value={editFaqAns}
                      onChange={(e) => setEditFaqAns(e.target.value)}
                      className="w-full rounded border border-surface-border px-2.5 py-1.5 text-xs"
                    />
                    <div className="flex gap-2">
                      <button
                        type="button"
                        onClick={() => handleFaqAction(f.id, "edit")}
                        className="rounded bg-primary-600 px-3 py-1 font-semibold text-white"
                      >
                        Save & Re-check
                      </button>
                      <button
                        type="button"
                        onClick={() => setEditingFaqId(null)}
                        className="rounded border border-surface-border px-3 py-1 text-ink-muted"
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                ) : (
                  <>
                    <p className="mt-2 font-semibold text-ink">{f.question}</p>
                    <p className="mt-1 text-ink-muted">{f.answer}</p>
                    <p className="mt-1 text-[11px] text-ink-muted">
                      Source:{" "}
                      {(f.source_clauses || [])
                        .map((sc) => `${sc.doc} (p.${sc.page})`)
                        .join(", ")}
                      {f.verified_by ? ` · Verified by ${f.verified_by} on ${f.verified_on}` : ""}
                    </p>
                  </>
                )}
              </div>
            ))}
        </div>
      </section>
    </main>
  );
}
