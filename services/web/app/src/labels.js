// Words shown to people for the codes the API returns (intake gate: services/api/app/gate.py).
export const REASONS = {
  junk: "System file, ignored",
  empty_or_too_small: "The file is empty or too small to be a document",
  too_large: "The file exceeds 10 MB",
  unsupported_type: "Unsupported format. Accepted: PDF, JPG, JPEG, PNG, TIFF, HEIC",
  type_mismatch: "The file content does not match its extension",
  damaged: "The file is damaged and cannot be opened",
  password_protected: "The PDF is password-protected. Please upload an unprotected copy",
  active_content: "Blocked for security: the PDF contains scripts or attachments",
  page_count: "Too many pages. Please split the file and upload each part",
  blank: "The page is blank",
  resolution: "The image resolution is too low. Please upload a clearer photo",
  upload_limit: "The upload limit (number of files or total size) has been reached",
};

export const RESULTS = {
  accepted: { text: "Accepted", tone: "good" },
  already_uploaded: { text: "Already uploaded", tone: "muted" },
  cross_outlet_copy: { text: "Already uploaded by another outlet", tone: "warn" },
  rejected: { text: "Rejected", tone: "bad" },
  retry: { text: "Retrying", tone: "muted" },
  failed: { text: "Failed. Please upload again", tone: "bad" },
  waiting: { text: "Waiting", tone: "muted" },
  sending: { text: "Uploading…", tone: "muted" },
  not_sent: { text: "Not sent", tone: "bad" },
};

export const PROCESSING = {
  receiving: "Receiving",
  queued: "Queued",
  processing: "Processing",
  done: "Done",
  error: "Error",
  upload_failed: "Upload failed",
  not_applicable: "—",
};

export const GATE = {
  accepted: "Accepted",
  rejected: "Rejected",
  already_uploaded: "Already uploaded",
  cross_outlet_copy: "Already uploaded by another outlet",
};

export const ROLE_NAMES = { staff: "Outlet staff", accountant: "Accountant", owner: "Owner", admin: "Admin" };

export const formatBytes = (n) =>
  n == null ? "" : n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(0)} KB` : `${(n / 1048576).toFixed(1)} MB`;

export const formatTime = (iso) => {
  if (!iso) return "";
  const d = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : `${iso}Z`); // API times are UTC
  return d.toLocaleString("en-GB", { timeZone: "Asia/Dubai", dateStyle: "medium", timeStyle: "short" });
};

// Review (flags.json "resolution_actions"; MANUAL_HOLD, PAYMENT_FAILED, TERMS_CONFIRM are added by books.reviews).
export const ACTIONS = {
  accept: "Accept as it is",
  fix_fields: "Correct the fields and approve",
  map_supplier: "Confirm the supplier",
  request_new_supplier: "Ask the admin to register the supplier",
  confirm_duplicate: "Confirm it is a duplicate",
  override_duplicate: "Not a duplicate (give a reason)",
  hold: "Put on hold (give a reason)",
  reject_document: "Reject the document",
  retry: "Process the document again",
  choose_terms_reading: "Choose how the payment terms are read",
  confirm_bank_details: "Confirm the bank details",
};

// One decision for a whole document on the Review screen (books.reviews.resolve_document).
export const DECISIONS = {
  save: "Save corrections and approve",
  hold: "Put on hold",
  reject: "Reject the document",
  request_supplier: "Ask the admin to register the supplier",
  confirm_duplicate: "Confirm it is a duplicate",
  not_duplicate: "Not a duplicate",
  choose_supplier: "Confirm the supplier",
};

export const SEVERITY_TONE = { high: "bad", medium: "warn", low: "muted" };

export const BATCH_STATUS = {
  preparing: { text: "Being prepared", tone: "muted" },
  needs_attention: { text: "Needs attention", tone: "bad" },
  pending_approval: { text: "Waiting for approval", tone: "warn" },
  rejected: { text: "Rejected", tone: "bad" },
  invalidated: { text: "Replaced", tone: "muted" },
  approved: { text: "Approved", tone: "good" },
  marked_paid: { text: "Paid", tone: "good" },
  archived: { text: "Closed", tone: "muted" },
};

export const LINE_TYPES = { pay: "Payment", credit_applied: "Credit applied", deferred: "Deferred", excluded: "Excluded", difference: "Difference" };

export const formatAED = (v) =>
  v == null || v === "" ? "" : Number(v).toLocaleString("en-AE", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

// Readable names for review flags (codes stay visible in small print).
export const FLAG_NAMES = {
  TOTAL_MISMATCH: "Totals do not reconcile", VAT_MISMATCH: "VAT amount does not reconcile",
  VALIDATOR_DISAGREES: "Calculation check failed", UNKNOWN_SUPPLIER: "Supplier not on file",
  AMBIGUOUS_SUPPLIER: "Supplier match uncertain", SUPPLIER_AMBIGUOUS: "Supplier match uncertain",
  SUPPLIER_NAME_MISMATCH: "Supplier name does not match the TRN", SUPPLIER_REQUESTED: "Supplier awaiting registration",
  TRN_MISMATCH: "TRN does not match the supplier record", DUPLICATE_BLOCKED: "Possible duplicate",
  MISSING_REQUIRED_FIELD: "Required field missing", FUTURE_OR_STALE_DATE: "Invoice date out of range",
  NON_AED_CURRENCY: "Foreign currency", LOW_CONFIDENCE_FIELD: "Field not clearly legible",
  LOW_CONFIDENCE_CLASS: "Document type uncertain", NOT_AP_DOCUMENT: "Not a payable document",
  MULTI_DOCUMENT_PDF: "Multiple documents in one file", WRONG_OUTLET: "Addressed to another outlet",
  NOT_ADDRESSED_TO_COMPANY: "Not addressed to Al Bahar", BANK_DETAILS_MISMATCH: "Bank details differ from the record",
  TERMS_AMBIGUOUS: "Payment terms unclear", TERMS_CONFIRM: "Payment terms to be confirmed", MANUAL_HOLD: "On hold",
  PAYMENT_FAILED: "Payment returned by the bank", ERROR_RETRIES_EXHAUSTED: "Document could not be processed",
  ERROR_UNREADABLE: "Document unreadable", INVOICED_NOT_RECEIVED: "Goods not yet received",
  PRICE_DIFFERENCE: "Price differs from the delivery", STATEMENT_UNKNOWN_PAYMENT: "Unrecognised payment on statement",
  BANK_RECENTLY_CHANGED: "Bank account recently changed", PAYMENT_CHECK_FAILED: "Payment calculation not verified",
};
export const CATEGORY_NAMES = {
  MISSING_INVOICE: "Invoice missing from our records", UNAPPLIED_CREDIT: "Credit note not yet applied",
  PRICE_DIFFERENCE: "Price difference", RECEIVED_NOT_INVOICED: "Delivered, not yet invoiced",
};
export const flagName = (code) => FLAG_NAMES[code] || code.replaceAll("_", " ").toLowerCase().replace(/^./, (c) => c.toUpperCase());

// Replaces CODE_NAMES inside a sentence written by the agents with their English names.
export const humanise = (text) => {
  if (!text) return "";
  const t = String(text).replace(/\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b/g, (c) =>
    (FLAG_NAMES[c] || CATEGORY_NAMES[c] || c).toLowerCase());
  return t.charAt(0).toUpperCase() + t.slice(1);
};

export const formatDate = (iso) => {
  if (!iso) return "";
  const d = new Date(String(iso).length <= 10 ? `${iso}T00:00:00Z` : (iso.endsWith("Z") || iso.includes("+") ? iso : `${iso}Z`));
  return d.toLocaleDateString("en-GB", { timeZone: "Asia/Dubai", day: "2-digit", month: "short", year: "numeric" });
};

export const initials = (name) => (name || "").replace(/[^\p{L}\s]/gu, " ").split(/\s+/).filter(Boolean)
  .filter((w, i, a) => i === 0 || i === a.length - 1).slice(0, 2).map((w) => w[0].toUpperCase()).join("");
