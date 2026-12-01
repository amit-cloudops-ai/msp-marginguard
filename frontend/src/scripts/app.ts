import { api, post, put, apiBaseConfigured } from "./api";
import { currentSession, signOut, signedInEmail } from "./auth";
import { completeManifest, formatMoney } from "./format";

type Customer = { id: string; customer_code?: string; display_name?: string; status?: string; billing_currency?: string; timezone?: string };
type Account = { account_id: string; role_arn: string; status: string; last_sync_status?: string; last_sync_at?: string; last_sync_error_code?: string };
type Recommendation = { id: string; customer_id: string; period: string; title: string; description: string; status: string; estimated_impact?: Record<string, string> };
const root = () => document.querySelector<HTMLElement>("#app-content")!;
const state: { view: string; tenant: string; customers: Customer[]; accounts: Account[]; recommendations: Recommendation[]; selectedCustomer: string; period: string; findings: any[]; investigation: any; lastProfitability: any } = {
  view: "overview", tenant: sessionStorage.getItem("mg_tenant") || "", customers: [], accounts: [], recommendations: [],
  selectedCustomer: "", period: new Date().toISOString().slice(0, 7), findings: [], investigation: null, lastProfitability: null,
};
const $ = <T extends HTMLElement>(selector: string) => document.querySelector<T>(selector);
const esc = (value: unknown) => String(value ?? "").replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]!);
const money = formatMoney;
const periodInput = (value = state.period) => '<label class="field">Reporting month<input type="month" name="period" value="' + esc(value) + '" required /></label>';
const customerOptions = (selected = state.selectedCustomer) => state.customers.map((c) => '<option value="' + esc(c.id) + '"' + (c.id === selected ? " selected" : "") + '>' + esc(c.display_name || c.customer_code || c.id) + '</option>').join("");
const completenessFields = () => '<fieldset class="completeness"><legend>Confirm source coverage for this period</legend><p class="field-hint">Only mark a source complete after reconciling it. Unknown data must remain unchecked.</p><div class="check-grid">' +
  [["revenue","Revenue"],["cloud_cost","Cloud costs"],["labour","Approved labour"],["other_direct_cost","Other direct costs"]].map(([key,label]) => '<label class="check-item"><input type="checkbox" name="complete_' + key + '" /> <span>' + label + '</span></label>').join("") + '</div></fieldset>';
function alertBox(message: string, kind = "info") { return '<div class="notice notice-' + kind + '" role="status">' + esc(message) + '</div>'; }
function pageHeader(kicker: string, title: string, desc: string, action = "") {
  return '<div class="page-heading"><div><p class="eyebrow">' + esc(kicker) + '</p><h1>' + esc(title) + '</h1><p class="page-description">' + esc(desc) + '</p></div>' + action + '</div>';
}
function metric(label: string, value: string, note: string, icon: string) {
  return '<article class="metric-card"><div class="metric-top"><span>' + label + '</span><span class="metric-icon">' + icon + '</span></div><strong>' + value + '</strong><small>' + note + '</small></article>';
}
function emptyState(title: string, detail: string, action = "") {
  return '<div class="empty-state"><span class="empty-mark">◇</span><h3>' + esc(title) + '</h3><p>' + esc(detail) + '</p>' + action + '</div>';
}
function setView(view: string) {
  state.view = view;
  document.querySelectorAll<HTMLButtonElement>("[data-view]").forEach((button) => button.classList.toggle("active", button.dataset.view === view));
  const labels: Record<string,string> = { overview:"Overview", customers:"Customers", imports:"Data imports", aws:"AWS connections", intelligence:"Findings & investigations", simulator:"Recovery simulator", approvals:"Action centre" };
  $("#crumb")!.textContent = labels[view] || "Workspace";
  $("#sidebar")?.classList.remove("sidebar-open");
  render();
}
async function loadCore() {
  const [customers, accounts, recommendations] = await Promise.allSettled([
    api<{customers:Customer[]}>("/v1/customers", {}, state.tenant),
    api<{accounts:Account[]}>("/v1/aws/accounts", {}, state.tenant),
    api<{recommendations:Recommendation[]}>("/v1/recommendations", {}, state.tenant),
  ]);
  state.customers = customers.status === "fulfilled" ? customers.value.customers || [] : [];
  state.accounts = accounts.status === "fulfilled" ? accounts.value.accounts || [] : [];
  state.recommendations = recommendations.status === "fulfilled" ? recommendations.value.recommendations || [] : [];
  const failures = [customers, accounts, recommendations].filter((r) => r.status === "rejected");
  return failures.length ? (failures[0] as PromiseRejectedResult).reason as Error : null;
}
function tenantPrompt() {
  return '<div class="tenant-prompt"><div class="prompt-icon">⌑</div><div><h3>Select your tenant workspace</h3><p>Enter the tenant ID supplied by your organisation administrator. The API validates your active membership on every request.</p></div><form id="tenant-first-form"><label class="field">Tenant ID<input name="tenant" placeholder="e.g. acme-managed-services" required value="' + esc(state.tenant) + '" /></label><button class="button button-primary" type="submit">Open workspace →</button></form></div>';
}
function renderOverview(error?: Error | null) {
  const pending = state.recommendations.filter((r) => (r.status || "PENDING") === "PENDING").length;
  const connected = state.accounts.filter((a) => a.status === "CONNECTED").length;
  const errorNotice = error ? alertBox(error.message + " If you have multiple tenant memberships, enter the tenant ID above and switch workspace.", "warning") : "";
  root().innerHTML = pageHeader("OPERATIONAL OVERVIEW", "Good work starts with clear numbers.", "A grounded view of your customer portfolio, cloud connections and open decisions.", '<button class="button button-primary" data-action="refresh">Refresh data <span>↻</span></button>') +
    errorNotice + (!state.tenant && error ? tenantPrompt() : "") +
    '<div class="metric-grid">' +
      metric("Customers", String(state.customers.length), "Visible in this tenant", "▤") +
      metric("AWS accounts", String(connected), state.accounts.length + " linked account records", "◈") +
      metric("Pending decisions", String(pending), "Require an operator review", "✓") +
      metric("Margin calculations", "On demand", "No unverified assumptions", "⌁") +
    '</div>' +
    '<div class="section-heading"><div><h2>Customer portfolio</h2><p>Customer-level financials appear after a period is reconciled.</p></div><button class="text-button" data-view="customers">View all customers →</button></div>' +
    (state.customers.length ? '<div class="table-wrap"><table><thead><tr><th>Customer</th><th>Customer code</th><th>Status</th><th>Currency</th><th>Financial status</th><th></th></tr></thead><tbody>' +
      state.customers.slice(0,8).map((c) => '<tr><td><strong>' + esc(c.display_name || c.id) + '</strong></td><td>' + esc(c.customer_code || "—") + '</td><td><span class="status-pill">' + esc(c.status || "Unknown") + '</span></td><td>' + esc(c.billing_currency || "—") + '</td><td><span class="status-muted">Not calculated</span></td><td><button class="text-button" data-customer="' + esc(c.id) + '">Open →</button></td></tr>').join("") +
      '</tbody></table></div>' : emptyState("No customer records yet", "Import your customer master CSV to begin building the portfolio.", '<button class="button button-primary" data-view="imports">Import customer data</button>')) +
    '<div class="two-col"><article class="surface-card"><div class="card-heading"><div><p class="eyebrow">CLOUD COST</p><h2>AWS connections</h2></div><span class="card-symbol">◈</span></div><p class="muted">Read-only Cost Explorer connections are scoped to this tenant.</p><div class="inline-stat"><strong>' + connected + '</strong><span>connected accounts</span></div><button class="button button-secondary" data-view="aws">Manage connections</button></article>' +
    '<article class="surface-card"><div class="card-heading"><div><p class="eyebrow">HUMAN APPROVAL</p><h2>Action centre</h2></div><span class="card-symbol">✓</span></div><p class="muted">Recommendations remain drafts until a permitted operator records a decision.</p><div class="inline-stat"><strong>' + pending + '</strong><span>awaiting review</span></div><button class="button button-secondary" data-view="approvals">Review recommendations</button></article></div>';
}
function renderCustomers() {
  const selected = state.customers.find((c) => c.id === state.selectedCustomer);
  root().innerHTML = pageHeader("CUSTOMER ECONOMICS", "Customer portfolio", "Inspect customer records and calculate margin only after confirming source completeness.") +
    (state.customers.length ? '<div class="customer-layout"><div class="customer-list surface-card"><div class="card-heading"><h2>Customers <span class="count-tag">' + state.customers.length + '</span></h2></div>' +
      state.customers.map((c) => '<button class="customer-row ' + (c.id === state.selectedCustomer ? "selected" : "") + '" data-customer="' + esc(c.id) + '"><span class="customer-avatar">' + esc((c.display_name || c.id).slice(0,1).toUpperCase()) + '</span><span><strong>' + esc(c.display_name || c.id) + '</strong><small>' + esc(c.customer_code || c.id) + '</small></span><span class="row-chevron">›</span></button>').join("") + '</div>' +
      '<div class="customer-detail surface-card">' + (selected ? renderCustomerDetail(selected) : '<div class="empty-state"><span class="empty-mark">↖</span><h3>Select a customer</h3><p>Choose a customer to review the financial position for a reporting month.</p></div>') + '</div></div>' :
      emptyState("Your customer list is empty", "Import customer records before calculating customer profitability.", '<button class="button button-primary" data-view="imports">Import customers</button>'));
}
function renderCustomerDetail(c: Customer) {
  return '<div class="card-heading"><div><p class="eyebrow">CUSTOMER PROFILE</p><h2>' + esc(c.display_name || c.id) + '</h2><p class="muted">' + esc(c.customer_code || c.id) + ' · ' + esc(c.status || "Status unknown") + '</p></div><span class="currency-chip">' + esc(c.billing_currency || "—") + '</span></div>' +
    '<form id="profit-form" data-customer-id="' + esc(c.id) + '" class="stack-form">' + periodInput() + completenessFields() + '<button class="button button-primary" type="submit">Calculate profitability →</button></form>' +
    (state.lastProfitability ? renderProfitability(state.lastProfitability) : '<div class="result-placeholder"><span>◫</span><strong>No calculation for this selection</strong><p>Margin is not shown until the period is calculated with an explicit completeness manifest.</p></div>');
}
function renderProfitability(result: any) {
  const cur = result.currency || "INR";
  const complete = result.completeness === "COMPLETE";
  return '<div class="result-panel"><div class="result-heading"><div><p class="eyebrow">CALCULATION RESULT</p><h3>' + esc(result.period) + ' financial position</h3></div><span class="status-pill ' + (complete ? "status-good" : "status-warn") + '">' + esc(result.completeness) + '</span></div>' +
    '<div class="result-grid">' +
      '<div><small>Revenue</small><strong>' + money(result.revenue,cur) + '</strong></div>' +
      '<div><small>Direct costs</small><strong>' + money(result.direct_costs,cur) + '</strong></div>' +
      '<div><small>Gross profit</small><strong>' + money(result.gross_profit,cur) + '</strong></div>' +
      '<div><small>Gross margin</small><strong>' + (result.gross_margin_pct == null ? "—" : Number(result.gross_margin_pct).toFixed(1) + "%") + '</strong></div>' +
    '</div>' +
    (complete ? "" : alertBox("Incomplete source coverage: " + (result.missing || []).join(", ") + ". Missing values are not treated as zero.", "warning")) +
    '<details class="provenance"><summary>Calculation provenance</summary><p>Calculation version ' + esc(result.calc_version) + ' · Fingerprint ' + esc(result.input_fingerprint) + '</p><p>' + esc((result.source_record_ids || []).length) + ' source records · ' + esc((result.allocation_methods || []).join(", ") || "No shared allocation applied") + '</p></details></div>';
}
function renderImports() {
  const types = ["customer","contract","revenue","cost","labour","ticket","sla_policy","sla_measurement","evidence"];
  root().innerHTML = pageHeader("DATA OPERATIONS", "Bring your source data together.", "Import validated CSV records into the active tenant. Each import profile is server-owned and schema checked.") +
    '<div class="import-layout"><section class="surface-card import-main"><div class="card-heading"><div><p class="eyebrow">CSV INGESTION</p><h2>Upload a source file</h2></div><span class="card-symbol">⇧</span></div>' +
    '<form id="import-form" class="stack-form"><label class="field">Record type<select name="entity" required>' + types.map((t) => '<option value="' + t + '">' + t.replaceAll("_"," ") + '</option>').join("") + '</select></label>' +
    '<label class="field">Import profile<select name="profile" required>' + types.map((t) => '<option value="canonical-csv-v1-' + t + '">Canonical CSV v1 · ' + t.replaceAll("_"," ") + '</option>').join("") + '</select></label>' +
    '<label class="field">CSV file<input name="file" type="file" accept=".csv,text/csv" required /></label><p class="field-hint">Maximum upload size: 1 MB. The complete file is validated before records are committed. A row error rejects the batch.</p>' +
    '<button class="button button-primary" type="submit">Validate and import →</button></form><div id="import-result"></div></section>' +
    '<aside class="surface-card guidance-card"><p class="eyebrow">BEFORE YOU IMPORT</p><h3>Keep your ledger trustworthy.</h3><ul class="guidance-list"><li>Use the canonical column names for the selected entity.</li><li>Amounts and quantities must be decimal strings.</li><li>Customer and contract references must already exist in this tenant.</li><li>Use stable source IDs so repeat imports remain idempotent.</li><li>Missing source coverage must not be represented as zero.</li></ul><p class="fine-print">Raw source files are archived in private tenant-scoped storage by the backend. Do not upload passwords, access keys or employee personal data.</p></aside></div>';
}
function renderAws() {
  root().innerHTML = pageHeader("CLOUD COST INGESTION", "AWS account connections", "Connect a customer account through the dedicated read-only role and request bounded Cost Explorer synchronisation.") +
    '<div class="two-col aws-top"><section class="surface-card"><div class="card-heading"><div><p class="eyebrow">CROSS-ACCOUNT ACCESS</p><h2>Connect an AWS account</h2></div><span class="card-symbol">◈</span></div><form id="aws-connect-form" class="stack-form"><label class="field">12-digit AWS account ID<input name="account_id" inputmode="numeric" pattern="[0-9]{12}" maxlength="12" placeholder="123456789012" required /></label><label class="field">Read-only role ARN<input name="role_arn" placeholder="arn:aws:iam::123456789012:role/MarginGuardCostExplorerReadOnly" required /></label><label class="field">External ID<input name="external_id" autocomplete="off" placeholder="External ID configured in the customer role trust policy" required /></label><p class="field-hint">The backend verifies role trust and account identity. It does not create or modify resources in the linked account.</p><button class="button button-primary" type="submit">Verify and connect →</button></form><div id="aws-connect-result"></div></section>' +
    '<section class="surface-card"><div class="card-heading"><div><p class="eyebrow">COST EXPLORER</p><h2>Synchronise costs</h2></div><span class="card-symbol">↻</span></div><form id="aws-sync-form" class="stack-form"><label class="field">Connected account<select name="account_id" required>' + state.accounts.filter((a) => a.status === "CONNECTED").map((a) => '<option value="' + esc(a.account_id) + '">' + esc(a.account_id) + '</option>').join("") + '</select></label><label class="field">Start date<input type="date" name="start" required /></label><label class="field">End date (exclusive)<input type="date" name="end" required /></label><p class="field-hint">One account per request, maximum 90 days and one bounded page. Cost Explorer calls may incur AWS charges.</p><button class="button button-secondary" type="submit">Run cost sync →</button></form><div id="aws-sync-result"></div></section></div>' +
    '<div class="section-heading"><div><h2>Linked accounts</h2><p>Connection and most recent sync status.</p></div><button class="text-button" data-action="refresh">Refresh ↻</button></div>' +
    (state.accounts.length ? '<div class="table-wrap"><table><thead><tr><th>Account ID</th><th>Role ARN</th><th>Connection</th><th>Last sync</th><th>Sync status</th></tr></thead><tbody>' + state.accounts.map((a) => '<tr><td><strong>' + esc(a.account_id) + '</strong></td><td class="mono">' + esc(a.role_arn) + '</td><td><span class="status-pill">' + esc(a.status) + '</span></td><td>' + esc(a.last_sync_at || "Never") + '</td><td>' + esc(a.last_sync_status || "NEVER") + '</td></tr>').join("") + '</tbody></table></div>' : emptyState("No AWS accounts connected", "Connect a customer account to start read-only Cost Explorer ingestion."));
}
function renderIntelligence() {
  root().innerHTML = pageHeader("MARGIN INTELLIGENCE", "Investigate what changed.", "Run deterministic deterioration rules first. Use the investigation agent to explain evidence, not to calculate financial facts.") +
    '<div class="surface-card workflow-card"><form id="findings-form" class="inline-form"><label class="field">Customer<select name="customer_id" required>' + customerOptions() + '</select></label>' + periodInput() + '<button class="button button-primary" type="submit">Detect deterioration →</button></form></div>' +
    (state.findings.length ? '<div class="section-heading"><div><h2>Deterministic findings</h2><p>' + state.findings.length + ' finding(s) returned from the engine.</p></div></div><div class="finding-list">' + state.findings.map((f) => '<article class="finding-card"><div class="finding-top"><span class="severity-pill">' + esc(f.severity || "REVIEW") + '</span><span class="muted">' + esc(f.rule_id || f.rule || "Rule-based signal") + '</span></div><h3>' + esc(f.title || f.signal || f.finding_id || "Margin deterioration signal") + '</h3><p>' + esc(f.description || f.explanation || "A deterministic rule identified a change that needs operator review.") + '</p><div class="finding-meta">Period ' + esc(f.period || state.period) + ' · ' + esc((f.source_record_ids || []).length) + ' source references</div></article>').join("") + '</div>' : emptyState("No findings loaded", "Select a customer and reporting month, then run the deterministic detector.")) +
    '<div class="surface-card investigation-card"><div class="card-heading"><div><p class="eyebrow">EVIDENCE-LED AI</p><h2>Investigate this period</h2></div><span class="card-symbol">⌁</span></div><form id="investigate-form" class="stack-form"><label class="field">Customer<select name="customer_id" required>' + customerOptions() + '</select></label>' + periodInput() + completenessFields() + '<button class="button button-secondary" type="submit">Run read-only investigation →</button></form><div id="investigation-result"></div></div>';
}
function renderSimulator() {
  root().innerHTML = pageHeader("WHAT-IF ANALYSIS", "Model a margin recovery scenario.", "Explore bounded changes against a complete financial baseline. Simulations are advisory and never modify the ledger.") +
    '<div class="sim-layout"><section class="surface-card"><div class="card-heading"><div><p class="eyebrow">BASELINE</p><h2>Choose a customer period</h2></div><span class="card-symbol">◫</span></div><form id="sim-form" class="stack-form"><label class="field">Customer<select name="customer_id" required>' + customerOptions() + '</select></label>' + periodInput() + completenessFields() +
    '<div class="scenario-fields"><h3>Recovery levers</h3><label class="field">Cloud cost reduction (%)<input name="cloud_cost_reduction_pct" type="number" min="0" max="100" step="0.1" value="0" /></label><label class="field">Labour hours reduction (%)<input name="labour_hours_reduction_pct" type="number" min="0" max="100" step="0.1" value="0" /></label><label class="field">Contract repricing (amount)<input name="contract_repricing" type="number" step="0.01" value="0" /></label><label class="field">Service tier revenue delta<input name="service_tier_revenue_delta" type="number" step="0.01" value="0" /></label><label class="field">Shared cost reallocation delta<input name="shared_cost_reallocation_delta" type="number" step="0.01" value="0" /></label></div><button class="button button-primary" type="submit">Run recovery simulation →</button></form></section><section class="surface-card result-column"><p class="eyebrow">SCENARIO OUTPUT</p><h2>Impact summary</h2><div id="simulation-result" class="result-placeholder"><span>◫</span><strong>Waiting for a scenario</strong><p>Complete the financial baseline before evaluating any recovery lever.</p></div></section></div>';
}
function renderApprovals() {
  root().innerHTML = pageHeader("GOVERNANCE", "Action centre", "Review evidence-backed recommendations and record an explicit approve or reject decision with a reason.") +
    (state.recommendations.length ? '<div class="recommendation-list">' + state.recommendations.map((r) => '<article class="recommendation-card"><div class="recommendation-head"><span class="status-pill ' + ((r.status || "PENDING") === "PENDING" ? "status-warn" : "status-good") + '">' + esc(r.status || "PENDING") + '</span><span class="muted">' + esc(r.customer_id) + ' · ' + esc(r.period) + '</span></div><h3>' + esc(r.title) + '</h3><p>' + esc(r.description) + '</p><div class="recommendation-actions">' + ((r.status || "PENDING") === "PENDING" ? '<button class="button button-primary button-small" data-decision="APPROVED" data-action-id="' + esc(r.id) + '">Approve</button><button class="button button-danger button-small" data-decision="REJECTED" data-action-id="' + esc(r.id) + '">Reject</button>' : '') + '<button class="button button-quiet button-small" data-audit="' + esc(r.id) + '">View audit history</button></div><div id="audit-' + esc(r.id) + '"></div></article>').join("") + '</div>' : emptyState("No recommendations to review", "Create a recommendation after investigating a customer margin finding."));
}
function render() {
  const views: Record<string, () => void> = { overview: () => renderOverview(), customers: renderCustomers, imports: renderImports, aws: renderAws, intelligence: renderIntelligence, simulator: renderSimulator, approvals: renderApprovals };
  (views[state.view] || views.overview)();
}
function readCompleteness(form: HTMLFormElement) {
  return completeManifest({
    revenue: form.querySelector<HTMLInputElement>('[name="complete_revenue"]')?.checked || false,
    cloud_cost: form.querySelector<HTMLInputElement>('[name="complete_cloud_cost"]')?.checked || false,
    labour: form.querySelector<HTMLInputElement>('[name="complete_labour"]')?.checked || false,
    other_direct_cost: form.querySelector<HTMLInputElement>('[name="complete_other_direct_cost"]')?.checked || false,
  });
}
function formData(form: HTMLFormElement) { return Object.fromEntries(new FormData(form).entries()); }
function showResult(target: string, content: string) { const node = document.querySelector<HTMLElement>(target); if (node) node.innerHTML = content; }
async function refresh() { const error = await loadCore(); renderOverview(error); }
function notifyError(target: string, error: unknown) { showResult(target, alertBox(error instanceof Error ? error.message : "The request failed.", "warning")); }
function bindEvents() {
  document.addEventListener("click", async (event) => {
    const target = (event.target as HTMLElement).closest<HTMLElement>("[data-view],[data-action],[data-customer],[data-decision],[data-audit]");
    if (!target) return;
    if (target.dataset.view) { setView(target.dataset.view); return; }
    if (target.dataset.action === "refresh") { await refresh(); return; }
    if (target.dataset.action === "create-recommendation") {
      const title = window.prompt("Recommendation title:");
      if (!title?.trim()) return;
      const description = window.prompt("Describe the recommended human action:");
      if (!description?.trim()) return;
      const impact = window.prompt("Estimated gross-profit impact (decimal amount; use 0 if not quantified):", "0");
      if (impact === null || !/^-?\\d+(\\.\\d+)?$/.test(impact.trim())) { window.alert("Enter a valid decimal impact."); return; }
      const customer = state.customers.find((item) => item.id === target.dataset.customer);
      const evidenceIds = JSON.parse(target.dataset.evidence || "[]");
      try {
        await post("/v1/recommendations", { customer_id: target.dataset.customer, period: target.dataset.period, title: title.trim(), description: description.trim(), evidence_ids: evidenceIds, estimated_impact: { currency: customer?.billing_currency || "INR", gross_profit_delta: impact.trim() }, confidence: "medium", limitations: ["Investigation output is advisory; validate source data and operational feasibility."], owner: "MSP operator" }, state.tenant);
        await loadCore(); setView("approvals");
      } catch (error) { window.alert(error instanceof Error ? error.message : "Recommendation could not be created."); }
      return;
    }
    if (target.dataset.customer) { state.selectedCustomer = target.dataset.customer; state.lastProfitability = null; setView("customers"); return; }
    if (target.dataset.decision) {
      const reason = window.prompt("Record the reason for this " + target.dataset.decision.toLowerCase() + " decision:");
      if (!reason?.trim()) return;
      target.setAttribute("disabled", "true");
      try {
        await post("/v1/recommendations/" + encodeURIComponent(target.dataset.actionId || "") + "/decision", { decision: target.dataset.decision, reason: reason.trim() }, state.tenant);
        await loadCore(); renderApprovals();
      } catch (error) { window.alert(error instanceof Error ? error.message : "Decision could not be saved."); target.removeAttribute("disabled"); }
      return;
    }
    if (target.dataset.audit) {
      try {
        const result = await api<any>("/v1/recommendations/" + encodeURIComponent(target.dataset.audit) + "/audit", {}, state.tenant);
        const host = $("#audit-" + CSS.escape(target.dataset.audit));
        if (host) host.innerHTML = '<div class="audit-panel"><strong>Audit history</strong>' + (result.audit_events || []).map((e: any) => '<p><b>' + esc(e.event || e.event_type || e.action || "Event") + '</b> · ' + esc(e.actor_sub || "Operator") + ' · ' + esc(e.created_at || "") + '</p>').join("") + '</div>';
      } catch (error) { window.alert(error instanceof Error ? error.message : "Audit history unavailable."); }
    }
  });
  document.addEventListener("submit", async (event) => {
    const form = event.target as HTMLFormElement;
    if (!(form instanceof HTMLFormElement)) return;
    event.preventDefault();
    if (form.id === "tenant-form" || form.id === "tenant-first-form") {
      const data = formData(form); state.tenant = String(data.tenant || "").trim(); sessionStorage.setItem("mg_tenant", state.tenant); await refresh(); return;
    }
    if (form.id === "profit-form") {
      const data = formData(form); state.period = String(data.period || state.period);
      try {
        const result = await post<any>("/v1/customers/" + encodeURIComponent(form.dataset.customerId || "") + "/profitability/" + encodeURIComponent(state.period), readCompleteness(form), state.tenant);
        state.lastProfitability = result; renderCustomers();
      } catch (error) { window.alert(error instanceof Error ? error.message : "Profitability calculation failed."); }
    }
    if (form.id === "import-form") {
      const data = new FormData(form); const file = data.get("file") as File;
      if (!file || file.size < 1 || file.size > 1_000_000) { showResult("#import-result", alertBox("Choose a CSV file between 1 byte and 1 MB.", "warning")); return; }
      const button = form.querySelector<HTMLButtonElement>("button[type=submit]"); if (button) button.disabled = true;
      try {
        const result = await api<any>("/v1/imports/" + encodeURIComponent(String(data.get("entity"))), {
          method: "POST", headers: { "Content-Type": "text/csv", "X-Import-Profile": String(data.get("profile")) }, body: await file.text()
        }, state.tenant);
        showResult("#import-result", '<div class="notice notice-success"><strong>Import ' + esc(result.status) + '</strong><p>' + esc(result.inserted) + ' inserted · ' + esc(result.duplicates) + ' duplicates · ' + esc(result.rows_seen) + ' rows read</p>' + ((result.errors || []).length ? '<ul>' + result.errors.map((e: any) => '<li>Row ' + esc(e.row) + ' · ' + esc(e.field) + ': ' + esc(e.message) + '</li>').join("") + '</ul>' : '') + '</div>');
        await loadCore();
      } catch (error) { notifyError("#import-result", error); }
      finally { if (button) button.disabled = false; }
    }
    if (form.id === "aws-connect-form") {
      const data = formData(form); const button = form.querySelector<HTMLButtonElement>("button"); if (button) button.disabled = true;
      try {
        const accountId = String(data.account_id);
        const result = await put<any>("/v1/aws/accounts/" + encodeURIComponent(accountId), { role_arn: data.role_arn, external_id: data.external_id }, state.tenant);
        await loadCore(); renderAws();
        showResult("#aws-connect-result", alertBox("Connected account " + result.account_id + ". Cost Explorer access is verified during sync.", "success"));
      } catch (error) { notifyError("#aws-connect-result", error); }
      finally { if (button) button.disabled = false; }
    }
    if (form.id === "aws-sync-form") {
      const data = formData(form);
      try {
        const result = await post<any>("/v1/aws/cost-sync", { account_id: data.account_id, start: data.start, end: data.end }, state.tenant);
        showResult("#aws-sync-result", alertBox("Cost sync " + result.status + ". Review the account status and imported cost records.", "success"));
        await loadCore();
      } catch (error) { notifyError("#aws-sync-result", error); }
    }
    if (form.id === "findings-form") {
      const data = formData(form); state.selectedCustomer = String(data.customer_id); state.period = String(data.period);
      try {
        const result = await post<any>("/v1/customers/" + encodeURIComponent(state.selectedCustomer) + "/findings/" + encodeURIComponent(state.period), {}, state.tenant);
        state.findings = result.findings || []; renderIntelligence();
      } catch (error) { window.alert(error instanceof Error ? error.message : "Detection failed."); }
    }
    if (form.id === "investigate-form") {
      const data = formData(form); const body = { completeness: readCompleteness(form) };
      showResult("#investigation-result", '<div class="loading-inline"><span class="spinner"></span> Investigating approved evidence…</div>');
      try {
        const result = await post<any>("/v1/customers/" + encodeURIComponent(String(data.customer_id)) + "/investigations/" + encodeURIComponent(String(data.period)), body, state.tenant);
        state.investigation = result;
        const persisted = await api<any>("/v1/customers/" + encodeURIComponent(String(data.customer_id)) + "/findings/" + encodeURIComponent(String(data.period)), {}, state.tenant);
        const evidence = (persisted.findings || []).map((finding: any) => finding.id).filter((value: unknown) => typeof value === "string");
        const recommendationControl = evidence.length
          ? '<button class="button button-secondary" id="create-recommendation" data-customer="' + esc(data.customer_id) + '" data-period="' + esc(data.period) + '" data-evidence="' + esc(JSON.stringify(evidence)) + '" data-action="create-recommendation">Create recommendation from persisted findings</button>'
          : '<p class="field-hint">Run deterministic detection for this customer and period before creating an action. The approval API requires persisted evidence or finding IDs.</p>';
        showResult("#investigation-result", '<div class="investigation-output"><p class="eyebrow">INVESTIGATION COMPLETE</p><h3>' + esc(result.summary || "Evidence-backed findings") + '</h3><pre>' + esc(JSON.stringify(result, null, 2)) + '</pre>' + recommendationControl + '</div>');
      } catch (error) { notifyError("#investigation-result", error); }
    }
    if (form.id === "sim-form") {
      const data = formData(form); const scenario: Record<string,string> = {};
      ["cloud_cost_reduction_pct","labour_hours_reduction_pct","contract_repricing","service_tier_revenue_delta","shared_cost_reallocation_delta"].forEach((key) => { if (String(data[key] ?? "0") !== "0") scenario[key] = String(data[key]); });
      showResult("#simulation-result", '<div class="loading-inline"><span class="spinner"></span> Calculating scenario…</div>');
      try {
        const result = await post<any>("/v1/customers/" + encodeURIComponent(String(data.customer_id)) + "/simulations/" + encodeURIComponent(String(data.period)), { completeness: readCompleteness(form), scenario }, state.tenant);
        const simulation = result.simulation || {};
        showResult("#simulation-result", '<div class="simulation-output"><span class="status-pill status-good">WHAT-IF ONLY</span><div class="result-grid"><div><small>Baseline gross profit</small><strong>' + money(simulation.baseline_gross_profit, simulation.currency || "INR") + '</strong></div><div><small>Scenario gross profit</small><strong>' + money(simulation.scenario_gross_profit, simulation.currency || "INR") + '</strong></div><div><small>Gross profit delta</small><strong>' + money(simulation.gross_profit_delta, simulation.currency || "INR") + '</strong></div><div><small>Scenario margin</small><strong>' + (simulation.scenario_gross_margin_pct == null ? "—" : Number(simulation.scenario_gross_margin_pct).toFixed(1) + "%") + '</strong></div></div><p class="field-hint">No ledger, contract, AWS resource or billing change was made.</p><details><summary>Full simulator output</summary><pre>' + esc(JSON.stringify(simulation,null,2)) + '</pre></details></div>');
      } catch (error) { notifyError("#simulation-result", error); }
    }
  });
  document.addEventListener("change", (event) => {
    const target = event.target as HTMLSelectElement;
    if (target.name === "entity") {
      const profile = document.querySelector<HTMLSelectElement>('[name="profile"]');
      if (profile) profile.value = "canonical-csv-v1-" + target.value;
    }
  });
}
async function boot() {
  bindEvents();
  $("#operator-email")!.textContent = signedInEmail();
  const tenantInput = $("#tenant-id") as HTMLInputElement; tenantInput.value = state.tenant;
  $("#signout")?.addEventListener("click", () => { signOut(); sessionStorage.removeItem("mg_tenant"); window.location.assign("/"); });
  $("#mobile-menu")?.addEventListener("click", () => $("#sidebar")?.classList.toggle("sidebar-open"));
  try {
    const session = await currentSession();
    if (!session) { window.location.assign("/"); return; }
    if (!apiBaseConfigured()) { root().innerHTML = alertBox("API endpoint is not configured. Set PUBLIC_API_BASE_URL before building the frontend.", "warning"); return; }
    const error = await loadCore(); renderOverview(error);
  } catch (error) {
    root().innerHTML = alertBox(error instanceof Error ? error.message : "Workspace could not be initialised.", "warning");
  }
}
export { boot };
