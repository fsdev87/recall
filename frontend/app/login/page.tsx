"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, Suspense, useState } from "react";
import { signIn, signUp } from "@/lib/api";
import { useAuth } from "@/components/AuthGate";
import { Button, Card, Field, InlineError, Route, Stop, inputClass } from "@/components/ui";

function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const { refresh } = useAuth();
  const [mode, setMode] = useState<"signin" | "signup">("signin");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(undefined);
    try {
      if (mode === "signin") await signIn(email, password);
      else await signUp(name, email, password);
      await refresh();
      const next = params.get("next");
      router.replace(next && next.startsWith("/") && !next.startsWith("//") ? next : "/");
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto grid max-w-4xl items-start gap-10 py-4 md:grid-cols-2 md:py-10">
      <div>
      <h1 className="text-4xl font-extrabold tracking-tight">{mode === "signin" ? "Sign in to Recall" : "Create your account"}</h1>
      <p className="mt-3 text-lg text-ink-600">
        Your memory is private to your account. Nothing is saved until you review it.
      </p>
      <div className="mt-8">
        <Route>
          <Stop>
            <p className="py-2.5 font-bold">Say it, type it or snap it</p>
          </Stop>
          <Stop tone="signal">
            <p className="py-2.5 font-bold">Check it against your own words</p>
          </Stop>
          <Stop>
            <p className="py-2.5 font-bold">Ask later, with sources</p>
          </Stop>
        </Route>
      </div>
      </div>
      <div>
      <Card className="p-5">
        <form onSubmit={submit} className="space-y-4">
          {mode === "signup" && (
            <Field label="Your name">
              <input className={inputClass} value={name} onChange={(e) => setName(e.target.value)} required maxLength={80} autoComplete="name" />
            </Field>
          )}
          <Field label="Email">
            <input className={inputClass} type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="email" />
          </Field>
          <Field label="Password" hint={mode === "signup" ? "At least 8 characters." : undefined}>
            <input
              className={inputClass}
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              minLength={mode === "signup" ? 8 : undefined}
              autoComplete={mode === "signin" ? "current-password" : "new-password"}
            />
          </Field>
          <InlineError error={error} />
          <Button type="submit" variant="primary" busy={busy} className="w-full">
            {mode === "signin" ? "Sign in" : "Create account"}
          </Button>
        </form>
      </Card>
      <p className="mt-4 text-center text-sm text-ink-600">
        {mode === "signin" ? "New to Recall?" : "Already have an account?"}{" "}
        <button
          type="button"
          className="font-medium text-brand-700 hover:underline"
          onClick={() => {
            setMode(mode === "signin" ? "signup" : "signin");
            setError(undefined);
          }}
        >
          {mode === "signin" ? "Create an account" : "Sign in"}
        </button>
      </p>
      </div>
    </div>
  );
}

export default function LoginPage() {
  return (
    <Suspense>
      <LoginForm />
    </Suspense>
  );
}
