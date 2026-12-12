"use client";

import { useState } from "react";
import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { Heading } from "@astryxdesign/core/Heading";
import { VStack } from "@astryxdesign/core/Stack";
import { TextInput } from "@astryxdesign/core/TextInput";
import { useWrite } from "@/lib/query";

type LoginResult = { must_change_password?: boolean };

/** Where to go after signing in: a path on this site only (no other origin, no control characters). */
export function safeNext(raw: string | null, origin: string = window.location.origin): string {
  // eslint-disable-next-line no-control-regex -- browsers drop tabs and newlines, so "/\t/x" would become "//x"
  if (!raw || !raw.startsWith("/") || raw.startsWith("//") || raw.includes("\\") || /[\u0000-\u001f\u007f]/.test(raw)) {
    return "/";
  }
  try {
    const url = new URL(raw, origin);
    // Normalising can turn "/a/..//evil.example" into "//evil.example", which the browser reads as another site.
    return url.origin === origin && !url.pathname.startsWith("//") ? url.pathname + url.search + url.hash : "/";
  } catch {
    return "/";
  }
}

export function LoginView() {
  const write = useWrite();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      const result = (await write("/api/auth/login", "POST", { email, password })) as LoginResult;
      if (result?.must_change_password) {
        window.location.assign("/account/password");
      } else {
        window.location.assign(safeNext(new URLSearchParams(window.location.search).get("next")));
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  };

  return (
    <VStack gap={3} align="start">
      <Heading level={1}>Sign in to Delivery Analytics</Heading>
      {error && <Banner status="error" title={error} />}
      <TextInput label="Email" type="email" autoComplete="username" width={360} value={email} onChange={setEmail} onEnter={submit} />
      <TextInput label="Password" type="password" autoComplete="current-password" width={360} value={password} onChange={setPassword} onEnter={submit} />
      <Button label="Sign in" variant="primary" isDisabled={busy || !email || !password} onClick={() => void submit()} />
    </VStack>
  );
}
