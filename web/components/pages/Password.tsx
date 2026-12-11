"use client";

import { useState } from "react";
import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { Heading } from "@astryxdesign/core/Heading";
import { VStack } from "@astryxdesign/core/Stack";
import { Text } from "@astryxdesign/core/Text";
import { TextInput } from "@astryxdesign/core/TextInput";
import { useApi, useWrite } from "@/lib/query";

export const MIN_LENGTH = 12;

export function PasswordView() {
  const write = useWrite();
  const me = useApi("/api/auth/me").data as { must_change_password?: boolean } | undefined;
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const tooShort = next.length > 0 && next.length < MIN_LENGTH;
  const mismatch = confirm.length > 0 && confirm !== next;
  const ready = Boolean(current) && next.length >= MIN_LENGTH && next === confirm && !busy;

  const submit = async () => {
    if (!ready) return;
    setBusy(true);
    setError(null);
    try {
      await write("/api/auth/password", "POST", { current_password: current, new_password: next });
      window.location.assign("/");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  };

  return (
    <VStack gap={3} align="start">
      <Heading level={1}>Change password</Heading>
      {me?.must_change_password && <Text type="supporting" as="p">Choose a new password before you continue.</Text>}
      {error && <Banner status="error" title={error} />}
      <TextInput label="Current password" type="password" autoComplete="current-password" width={360} value={current} onChange={setCurrent} />
      <TextInput
        label="New password"
        type="password"
        autoComplete="new-password"
        width={360}
        description={`At least ${MIN_LENGTH} characters.`}
        status={tooShort ? { type: "error", message: `Use at least ${MIN_LENGTH} characters.` } : undefined}
        value={next}
        onChange={setNext}
      />
      <TextInput
        label="Confirm new password"
        type="password"
        autoComplete="new-password"
        width={360}
        status={mismatch ? { type: "error", message: "The passwords do not match." } : undefined}
        value={confirm}
        onChange={setConfirm}
        onEnter={submit}
      />
      <Button label="Change password" variant="primary" isDisabled={!ready} onClick={() => void submit()} />
    </VStack>
  );
}
