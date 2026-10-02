import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { ApiError, register } from "./api";
import { useAuth } from "./context";
import type { Field, FieldErrors } from "./types";
import { validate, type FormValues } from "./validation";
import { getReturnTo } from "./returnTo";

export function AuthForm({ registering = false }: { registering?: boolean }) {
  const auth = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const initial = location.state as { email?: string; message?: string } | null;
  const [values, setValues] = useState<FormValues>({ name: "", email: initial?.email ?? "", password: "", confirmPassword: "" });
  const [errors, setErrors] = useState<FieldErrors>({});
  const accountCreated = initial?.message === "Account created. Please sign in.";
  const [notice, setNotice] = useState(accountCreated ? "" : initial?.message ?? "");
  const [pending, setPending] = useState(false);
  const [visible, setVisible] = useState<Partial<Record<Field, boolean>>>({});
  const inputs = useRef<Partial<Record<Field, HTMLInputElement | null>>>({});
  const operation = useRef<AbortController | null>(null);
  const busy = useRef(false);
  const focusAfterRequest = useRef<Field | null>(null);
  useEffect(() => () => { operation.current?.abort(); }, []);
  useEffect(() => {
    if (!pending && focusAfterRequest.current) {
      inputs.current[focusAfterRequest.current]?.focus();
      focusAfterRequest.current = null;
    }
  }, [pending]);
  const returnTo = getReturnTo(location.state);
  if (auth.status === "authenticated" && auth.user) return <Navigate to={returnTo} replace />;
  const fields: Field[] = registering ? ["name", "email", "password", "confirmPassword"] : ["email", "password"];
  const labels: Record<Field, string> = { name: "Name", email: "Email", password: "Password", confirmPassword: "Confirm password" };
  const focusError = (next: FieldErrors) => inputs.current[fields.find(field => next[field]) ?? "email"]?.focus();
  const clearPasswords = () => setValues(current => ({ ...current, password: "", confirmPassword: "" }));
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy.current) return;
    const next = validate(values, registering);
    setErrors(next);
    setNotice("");
    if (Object.keys(next).length) { focusError(next); return; }
    busy.current = true;
    setPending(true);
    const controller = new AbortController();
    operation.current = controller;
    const email = values.email.trim().toLowerCase();
    try {
      if (registering) {
        const user = await register({ name: values.name.trim(), email, password: values.password }, controller.signal);
        if (controller.signal.aborted) return;
        clearPasswords();
        navigate("/login", { replace: true, state: { email: user.email, message: "Account created. Please sign in.", returnTo } });
      } else {
        await auth.signIn({ email, password: values.password });
        clearPasswords();
      }
    } catch (error) {
      if (controller.signal.aborted || (error instanceof DOMException && error.name === "AbortError")) return;
      setNotice(error instanceof Error ? error.message : "Something went wrong. Please try again.");
      if (error instanceof ApiError) {
        setErrors(error.fieldErrors);
        if (Object.keys(error.fieldErrors).length) focusAfterRequest.current = fields.find(field => error.fieldErrors[field]) ?? null;
        if (error.code === "INVALID_CREDENTIALS") { clearPasswords(); focusAfterRequest.current = "password"; }
      }
    } finally {
      busy.current = false;
      if (!controller.signal.aborted) setPending(false);
    }
  }
  return <section className="auth-page" aria-labelledby="auth-title">
    <h1 id="auth-title">{registering ? "Create account" : "Sign in"}</h1>
    <p className="page-purpose">{registering ? "Create an account to reserve campus rooms and equipment." : "Sign in to access shared campus rooms and equipment."}</p>
    {accountCreated && !notice && !auth.message && <section className="confirmation-panel" aria-labelledby="confirmation-title">
      <h2 id="confirmation-title">Account created</h2>
      <p>Account created. Please sign in.</p>
    </section>}
    <div className="auth-layout">
    <aside className="auth-intro" aria-label="About Allocat">
      <span className="panel-wordmark">Allocat</span>
      <p>Find and reserve the rooms and equipment you need on campus.</p>
    </aside>
    <div className="auth-card">
      <h2>{registering ? "Your account details" : "Sign in to your account"}</h2>
      {auth.status === "loadingUser" ? <div className="account-loading" role="status" aria-live="polite">
        <p className={auth.message ? "form-notice" : undefined} role={auth.message ? "alert" : undefined}>{auth.message || "Loading your account…"}</p>
        {!auth.message && <div className="loading-placeholder" aria-hidden="true"><span /><span /></div>}
        {auth.message && <button type="button" className="primary-button" disabled={pending} aria-label="Retry account lookup" onClick={async () => {
          setPending(true);
          try { await auth.retryUser(); } catch { /* The provider announces the retry error. */ }
          finally { setPending(false); }
        }}>{pending ? "Loading…" : "Retry"}</button>}
        <button className="text-button" type="button" onClick={() => { clearPasswords(); setNotice(""); auth.signOut(); }}>Back to sign in</button>
      </div> : <form noValidate onSubmit={submit} aria-busy={pending}>
        <div className="form-notice" role="alert">{notice || auth.message}</div>
        <fieldset disabled={pending}>
        <legend className="sr-only">{registering ? "Create account details" : "Sign in details"}</legend>
        {fields.map(field => {
          const password = field === "password" || field === "confirmPassword";
          const hint = registering && field === "password";
          return <div className="form-field" key={field}><label htmlFor={field}>{labels[field]}</label>
            {hint && <p id="password-hint" className="field-hint">Use 15–128 characters. A memorable phrase works well.</p>}
            <div className={password ? "password-input" : ""}>
              <input id={field} name={field} ref={input => { inputs.current[field] = input; }}
                type={password ? visible[field] ? "text" : "password" : field === "email" ? "email" : "text"}
                autoComplete={field === "name" ? "name" : field === "email" ? "username" : registering ? "new-password" : "current-password"}
                autoCapitalize={field === "email" ? "none" : undefined} spellCheck={field === "name"}
                required disabled={pending} value={values[field]}
                aria-invalid={!!errors[field]} aria-describedby={[hint ? "password-hint" : "", errors[field] ? `${field}-error` : ""].filter(Boolean).join(" ") || undefined}
                onBlur={() => setErrors(current => ({ ...current, [field]: validate(values, registering)[field] }))}
                onChange={event => {
                  const next = { ...values, [field]: event.target.value };
                  setValues(next);
                  setErrors(current => {
                    const checked = validate(next, registering);
                    return { ...current, ...(current[field] ? { [field]: checked[field] } : {}),
                      ...(field === "password" && current.confirmPassword ? { confirmPassword: checked.confirmPassword } : {}) };
                  });
                }} />
              {password && <button type="button" className="show-password" disabled={pending} aria-label={`${visible[field] ? "Hide" : "Show"} ${labels[field].toLowerCase()}`} aria-pressed={!!visible[field]}
                onClick={() => setVisible(current => ({ ...current, [field]: !current[field] }))}>{visible[field] ? "Hide" : "Show"}</button>}
            </div>
            {errors[field] && <p id={`${field}-error`} className="field-error">{errors[field]}</p>}
          </div>;
        })}
        <button type="submit" className="primary-button" disabled={pending}>{pending ? registering ? "Creating account…" : "Signing in…" : registering ? "Create account" : "Sign in"}</button>
        </fieldset>
      </form>}
      <p className="auth-switch">{registering ? "Already have an account? " : "New to Allocat? "}<Link to={registering ? "/login" : "/register"} state={{ returnTo }}>{registering ? "Sign in" : "Create an account"}</Link></p>
    </div></div>
  </section>;
}
