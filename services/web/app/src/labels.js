// Words shown to people for the codes the API returns (intake gate: services/api/app/gate.py).
export const REASONS = {
  junk: "System file, ignored",
  empty_or_too_small: "Empty or too small to be a document",
  too_large: "Too large (max 10 MB per file)",
  unsupported_type: "Not a PDF, JPG, PNG, TIFF or HEIC file",
  type_mismatch: "The name says PDF/image but the content is something else",
  damaged: "Damaged: cannot be opened",
  password_protected: "Password-protected PDF: upload it without the password",
  active_content: "Blocked: the PDF contains scripts or attachments",
  page_count: "Too many pages: split it and upload the parts",
  blank: "Blank: no text and no images",
  resolution: "Image too small to read: take a clearer photo",
  upload_limit: "This upload already has the maximum files or size",
};

export const RESULTS = {
  accepted: { text: "Accepted", tone: "good" },
  already_uploaded: { text: "Already uploaded", tone: "muted" },
  cross_outlet_copy: { text: "Copy of another outlet's file", tone: "warn" },
  rejected: { text: "Rejected", tone: "bad" },
  retry: { text: "Retrying", tone: "muted" },
  failed: { text: "Failed: upload again", tone: "bad" },
  waiting: { text: "Waiting", tone: "muted" },
  sending: { text: "Uploading…", tone: "muted" },
  not_sent: { text: "Not sent", tone: "bad" },
};

export const PROCESSING = {
  receiving: "Receiving",
  queued: "Waiting for the Invoice Agent",
  processing: "Being read",
  done: "Done",
  error: "Error",
  upload_failed: "Upload failed",
  not_applicable: "—",
};

export const GATE = {
  accepted: "Accepted",
  rejected: "Rejected",
  already_uploaded: "Already uploaded",
  cross_outlet_copy: "Copy of another outlet's file",
};

export const ROLE_NAMES = { staff: "Outlet staff", accountant: "Accountant", owner: "Owner", admin: "Admin" };

export const formatBytes = (n) =>
  n == null ? "" : n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(0)} KB` : `${(n / 1048576).toFixed(1)} MB`;

export const formatTime = (iso) => {
  if (!iso) return "";
  const d = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : `${iso}Z`); // API times are UTC
  return d.toLocaleString("en-GB", { timeZone: "Asia/Dubai", dateStyle: "medium", timeStyle: "short" });
};
