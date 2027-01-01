import { createRoot } from "react-dom/client";
import { useState, useEffect, type FormEvent } from "react";
import {
  Landmark,
  ArrowRight,
  ArrowLeft,
  Plus,
  Search,
  CircleCheck,
  FileText,
  LogOut,
  Clock3,
  Download,
  ChevronRight,
  ClipboardList,
  RefreshCw,
  Bell,
  Building2,
  CircleX,
  UploadCloud,
} from "lucide-react";
import { City } from "./City";
import "./styles.css";

type Case = {
  id: string;
  title: string;
  category: string;
  created: string;
  status: string;
  address: string;
  applicant: string;
  unread: number;
};
type Details = Case & {
  processing: boolean;
  failed: boolean;
  description: string;
  filename: string;
  excerpt: string;
  events: {
    id: number;
    name: string;
    status: string;
    note: string;
    stamp: string;
  }[];
};
type Data = {
  user: { name: string; email: string; role: string };
  cases: Case[];
  total: number;
  counts: Record<string, number>;
  notices: number;
  categories: string[];
};
const statuses = ["Submitted", "In review", "Approved", "Rejected"];
const icons = [ClipboardList, Clock3, CircleCheck, CircleX];
function date(s: string) {
  return new Date(s).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}
async function api(path: string, body?: unknown) {
  const form = body instanceof FormData;
  const r = await fetch("/api/" + path, {
    method: body ? "POST" : "GET",
    headers: {
      "X-GovPermit": "1",
      ...(form ? {} : { "Content-Type": "application/json" }),
    },
    body: form ? body : JSON.stringify(body),
  });
  const value = await r.json().catch(() => ({
    detail: "The service could not complete this request. Try again.",
  }));
  if (!r.ok) {
    if (r.status === 401 && path !== "login" && path !== "dashboard")
      location.reload();
    throw new Error(
      typeof value.detail === "string"
        ? value.detail
        : "Check the form and try again.",
    );
  }
  return value;
}
function Badge({ status }: { status: string }) {
  return (
    <span className={"badge s" + statuses.indexOf(status)}>
      <i />
      {status}
    </span>
  );
}
function App() {
  const [data, setData] = useState<Data>(),
    [loading, setLoading] = useState(true),
    [signup, sign] = useState(false);
  const [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [filter, pick] = useState("All"),
    [query, search] = useState("");
  const [view, setView] = useState<"home" | "new" | "details">("home"),
    [current, show] = useState<Details>(),
    [unread, notify] = useState(false);
  const [note, comment] = useState(""),
    [filename, choose] = useState("");
  const [portal, setPortal] = useState("local");
  const reviewer = data?.user.role === "Reviewer";
  const [page, turn] = useState(1);
  const params = new URLSearchParams({
    page: String(page),
    q: query,
    status: filter,
    unread: String(unread),
  });
  const fetchPath = "dashboard?" + params;
  const refresh = async () => setData(await api(fetchPath));
  const active = Boolean(data);
  useEffect(() => {
    if (!active || view !== "home") return;
    let cancelled = false;
    const timer = setTimeout(
      () =>
        api(fetchPath)
          .then((value) => {
            if (!cancelled) setData(value);
          })
          .catch((err) => {
            if (!cancelled) setError(err.message);
          }),
      160,
    );
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [active, fetchPath, view]);
  useEffect(() => {
    api("settings")
      .then((s) => {
        setPortal(s.portal);
        return api("dashboard").then(setData);
      })
      .catch((e) => {
        if (e.message !== "Please sign in again.") setError(e.message);
      })
      .finally(() => setLoading(false));
  }, []);
  async function run(f: () => Promise<unknown>) {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await f();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  function go(page: typeof view = "home") {
    turn(1);
    setView(page);
    setError("");
    comment("");
    choose("");
    search("");
    pick("All");
    notify(false);
    window.scrollTo(0, 0);
  }
  function auth(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    run(async () => {
      await api(signup ? "register" : "login", Object.fromEntries(form));
      await refresh();
      go();
    });
  }
  async function open(id: string) {
    const c = await api("cases/" + id);
    if (!reviewer && c.unread)
      await api(
        "cases/" + id + "/read?through=" + c.events[c.events.length - 1].id,
        {},
      );
    await refresh();
    show(c);
    go("details");
  }
  function decide(status: string) {
    run(async () => {
      await api("cases/" + current!.id + "/decision", { status, note });
      await open(current!.id);
    });
  }
  const messages = data?.notices || 0;
  const rows = data?.cases || [];
  const anyCases = Object.keys(data?.counts || {}).length > 0;
  const warning = error && (
    <p className="error" role="alert">
      {error}
    </p>
  );
  const button = (text: string) => (
    <button type="submit" disabled={busy} className="primary">
      {busy ? "Please wait…" : text}
      <ArrowRight size={18} />
    </button>
  );
  const back = (
    <button className="link" onClick={() => go()}>
      <ArrowLeft size={16} /> Back to {reviewer ? "queue" : "applications"}
    </button>
  );
  return (
    <>
      <header>
        <nav>
          <button className="brand" onClick={() => (data ? go() : sign(false))}>
            <Landmark size={28} />
            GovPermit
          </button>
          <span className="division">City of Northbridge</span>
          <span className="grow" />
          {data ? (
            <>
              {!reviewer && (
                <button
                  aria-label="Unread updates"
                  className="bell"
                  onClick={() => {
                    go();
                    notify(true);
                  }}
                >
                  <Bell size={19} />
                  {messages > 0 && <b>{messages}</b>}
                </button>
              )}
              <span className="user">
                <b>{data.user.name}</b>
                <small>{data.user.role}</small>
              </span>
              <button
                aria-label="Sign out"
                title="Sign out"
                onClick={() =>
                  run(async () => {
                    const result = await api("logout", {});
                    if (result.logout) location.assign(result.logout);
                    setData(undefined);
                    show(undefined);
                    sign(false);
                    go();
                  })
                }
              >
                <LogOut size={19} />
              </button>
            </>
          ) : (
            <small className="sandbox">Training portal</small>
          )}
        </nav>
      </header>
      {loading ? (
        <main>Loading portal…</main>
      ) : !data ? (
        <main className="welcome">
          <section className="intro">
            <div className="eyebrow">
              NORTHBRIDGE &nbsp; / &nbsp; PERMIT SERVICES
            </div>
            <h1>
              From application
              <br />
              to <em>approval.</em>
            </h1>
            <p>
              Apply for a city permit, submit your documents and follow each
              step of the review.
            </p>
            <City />
          </section>
          <section className="account">
            <h2>{signup ? "Create your account" : "Welcome back"}</h2>
            <p>
              {signup
                ? "Register as a Northbridge resident."
                : "Sign in to your permit workspace."}
            </p>
            {portal !== "local" ? (
              <>
                <a className="primary" href="/api/signin">
                  {portal === "Entra"
                    ? "Sign in with Microsoft"
                    : "Sign in as " + portal.toLowerCase()}
                  <ArrowRight size={18} />
                </a>
                {warning}
              </>
            ) : (
              <>
                <form onSubmit={auth} key={String(signup)}>
                  {signup && (
                    <label>
                      Full name
                      <input
                        name="name"
                        minLength={2}
                        maxLength={60}
                        required
                        autoComplete="name"
                        placeholder="Michael Rivera"
                      />
                    </label>
                  )}
                  <label>
                    Email address
                    <input
                      type="email"
                      required
                      name="email"
                      autoComplete="username"
                      placeholder="you@example.com"
                    />
                  </label>
                  <label>
                    Password
                    <input
                      type="password"
                      name="password"
                      autoComplete={
                        signup ? "new-password" : "current-password"
                      }
                      minLength={signup ? 12 : 1}
                      maxLength={128}
                      required
                      placeholder={
                        signup
                          ? "At least 12 characters"
                          : "Enter your password"
                      }
                    />
                  </label>
                  {warning}
                  {button(signup ? "Create account" : "Sign in")}
                </form>
                <div className="switch">
                  {signup ? "Already registered?" : "First time here?"}{" "}
                  <button
                    className="link"
                    onClick={() => {
                      sign(!signup);
                      setError("");
                    }}
                  >
                    {signup ? "Sign in" : "Create an account"}
                  </button>
                </div>
              </>
            )}
          </section>
        </main>
      ) : (
        <main>
          {view === "home" ? (
            <>
              <section className="banner">
                <div>
                  <div className="eyebrow">
                    {reviewer ? "AGENCY WORKSPACE" : "RESIDENT WORKSPACE"}
                  </div>
                  <h1>
                    {reviewer ? "Permit review queue" : "My applications"}
                  </h1>
                  <p>
                    {reviewer
                      ? "Review supporting documents and record decisions."
                      : "Track your permits and read updates from the city."}
                  </p>
                </div>
                {!reviewer && (
                  <button className="primary" onClick={() => go("new")}>
                    <Plus size={19} />
                    New application
                  </button>
                )}
              </section>
              {warning}
              <div className="stats">
                {statuses.map((s, i) => {
                  const Icon = icons[i];
                  return (
                    <button
                      key={s}
                      onClick={() => {
                        turn(1);
                        pick(filter === s ? "All" : s);
                        notify(false);
                      }}
                      aria-pressed={filter === s}
                    >
                      <div className={"ico s" + i}>
                        <Icon size={22} />
                      </div>
                      <span>
                        {s}
                        <strong>{data.counts[s] || 0}</strong>
                      </span>
                    </button>
                  );
                })}
              </div>
              <section className="panel">
                <div className="tools">
                  <h2>
                    {unread
                      ? "Unread updates"
                      : filter === "All"
                        ? "All applications"
                        : filter}{" "}
                    <small>({data.total})</small>
                  </h2>
                  {(filter !== "All" || unread || query) && (
                    <button className="link" onClick={() => go()}>
                      Clear
                    </button>
                  )}
                  <span className="grow" />
                  <label className="search">
                    <Search size={18} />
                    <input
                      placeholder="Search applications"
                      aria-label="Search applications"
                      value={query}
                      maxLength={120}
                      onChange={(e) => {
                        turn(1);
                        search(e.target.value);
                      }}
                    />
                  </label>
                  <button
                    title="Refresh"
                    aria-label="Refresh"
                    onClick={() => run(refresh)}
                  >
                    <RefreshCw size={18} />
                  </button>
                </div>
                <div className="columns headings">
                  <span>Project</span>
                  <span>{reviewer ? "Applicant" : "Category"}</span>
                  <span>Submitted</span>
                  <span>Status</span>
                </div>
                {!rows.length && (
                  <div className="empty">
                    <Building2 size={42} />
                    <h3>
                      {anyCases
                        ? "No matching applications"
                        : "No applications yet"}
                    </h3>
                    <p>
                      {anyCases
                        ? "Try another search or clear your filters."
                        : reviewer
                          ? "New submissions will appear here."
                          : "Choose New application to start your first permit."}
                    </p>
                  </div>
                )}
                {rows.map((c) => (
                  <button
                    className="columns row"
                    key={c.id}
                    onClick={() => run(() => open(c.id))}
                  >
                    <span>
                      <b>{c.title}</b>
                      <small>
                        {c.id}
                        {c.unread && !reviewer ? " • New update" : ""}
                      </small>
                    </span>
                    <span>{reviewer ? c.applicant : c.category}</span>
                    <span>{date(c.created)}</span>
                    <Badge status={c.status} />
                    <ChevronRight size={17} />
                  </button>
                ))}
                {(data.total > 25 || page > 1) && (
                  <div className="tools">
                    <button
                      className="link"
                      disabled={page === 1}
                      onClick={() => turn(page - 1)}
                    >
                      Previous
                    </button>
                    <span>
                      Page {page} of {Math.max(1, Math.ceil(data.total / 25))}
                    </span>
                    <button
                      className="link"
                      disabled={page * 25 >= data.total}
                      onClick={() => turn(page + 1)}
                    >
                      Next
                    </button>
                  </div>
                )}
              </section>
            </>
          ) : view === "new" ? (
            <div className="narrow">
              {back}
              <h1>New application</h1>
              <p>
                All fields are required. Use fictional details for this training
                portal.
              </p>
              <form
                className="panel padded"
                onSubmit={(e) => {
                  e.preventDefault();
                  const f = new FormData(e.currentTarget);
                  run(async () => {
                    const result = await api("cases", f);
                    await open(result.id);
                  });
                }}
              >
                <label>
                  Permit category
                  <select name="category" required defaultValue="">
                    <option value="" disabled>
                      Select a permit type
                    </option>
                    {data.categories.map((x) => (
                      <option key={x}>{x}</option>
                    ))}
                  </select>
                </label>
                <label>
                  Project name
                  <input
                    required
                    minLength={3}
                    maxLength={80}
                    name="title"
                    placeholder="Covered front porch"
                  />
                </label>
                <label>
                  Site address
                  <input
                    required
                    minLength={3}
                    maxLength={120}
                    name="address"
                    placeholder="218 Willow Lane"
                  />
                </label>
                <label>
                  Project description
                  <textarea
                    name="description"
                    required
                    minLength={3}
                    maxLength={1200}
                    rows={4}
                    placeholder="Describe the proposed work."
                  />
                </label>
                <label>
                  Supporting document
                  <span className="upload">
                    <UploadCloud />
                    {filename || "Choose a file"}
                    <small>
                      Single-page PDF with text or TXT · 2 MB maximum
                    </small>
                    <input
                      type="file"
                      name="document"
                      required
                      accept=".pdf,.txt"
                      onChange={(e) => choose(e.target.files?.[0]?.name || "")}
                    />
                  </span>
                </label>
                {warning}
                {button("Submit application")}
              </form>
            </div>
          ) : (
            current && (
              <>
                {back}
                <div className="title">
                  <h1>{current.title}</h1>
                  <Badge status={current.status} />
                </div>
                <p className="ref">
                  {current.id} &nbsp; / &nbsp; {current.category} permit
                </p>
                {warning}
                <div className="detail">
                  <div>
                    <section className="panel padded">
                      <h2>Application details</h2>
                      <small>Applicant</small>
                      <b>{current.applicant}</b>
                      <small>Site address</small>
                      <b>{current.address}</b>
                      <small>Project description</small>
                      <p>{current.description}</p>
                      <hr />
                      <h3>Supporting document</h3>
                      {current.processing ? (
                        <>
                          <p>
                            {current.failed
                              ? "Document processing failed. Contact the permit office with your application number."
                              : "Processing the upload. Review is available once processing finishes."}
                          </p>
                          <button
                            className="link"
                            onClick={() => run(() => open(current.id))}
                          >
                            Check status
                          </button>
                        </>
                      ) : (
                        <>
                          <a
                            className="file"
                            href={"/api/cases/" + current.id + "/document"}
                            download
                          >
                            <FileText size={18} />
                            {current.filename}
                            <Download size={17} />
                          </a>
                          <details open={reviewer}>
                            <summary>Extracted text preview</summary>
                            <pre>{current.excerpt}</pre>
                          </details>
                        </>
                      )}
                    </section>
                  </div>
                  <aside>
                    {reviewer &&
                      !current.processing &&
                      statuses.indexOf(current.status) < 2 && (
                        <section className="panel padded">
                          <h2>Review actions</h2>
                          {current.status === "Submitted" ? (
                            <button
                              className="primary"
                              disabled={busy}
                              onClick={() => decide("In review")}
                            >
                              Start review
                              <ArrowRight size={18} />
                            </button>
                          ) : (
                            <>
                              <label>
                                Decision note
                                <textarea
                                  rows={4}
                                  maxLength={800}
                                  value={note}
                                  placeholder="Explain your decision to the resident."
                                  onChange={(e) => comment(e.target.value)}
                                />
                              </label>
                              <div className="actions">
                                <button
                                  className="primary"
                                  disabled={busy || note.trim().length < 3}
                                  onClick={() => decide("Approved")}
                                >
                                  Approve
                                </button>
                                <button
                                  className="reject"
                                  disabled={busy || note.trim().length < 3}
                                  onClick={() => decide("Rejected")}
                                >
                                  Reject
                                </button>
                              </div>
                            </>
                          )}
                        </section>
                      )}
                    {current.status === "Approved" && (
                      <a
                        className="primary permit"
                        href={"/api/cases/" + current.id + "/permit"}
                        download
                      >
                        <Download size={18} />
                        Download permit PDF
                      </a>
                    )}
                    <section className="panel padded">
                      <h2>Application history</h2>
                      {current.events
                        .slice()
                        .reverse()
                        .map((e) => (
                          <article key={e.status}>
                            <b>{e.status}</b>
                            <p>{e.note}</p>
                            <small>
                              {e.name} · {date(e.stamp)}
                            </small>
                          </article>
                        ))}
                    </section>
                  </aside>
                </div>
              </>
            )
          )}
        </main>
      )}
      <footer>
        GovPermit &nbsp; / &nbsp; Training environment &nbsp; · &nbsp; Use
        fictional data only
      </footer>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
