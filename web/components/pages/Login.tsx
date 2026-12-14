"use client";

import { useEffect, useState } from "react";
import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { Grid } from "@astryxdesign/core/Grid";
import { ProgressBar } from "@astryxdesign/core/ProgressBar";
import { Heading } from "@astryxdesign/core/Heading";
import { HStack, VStack } from "@astryxdesign/core/Stack";
import { Text } from "@astryxdesign/core/Text";
import { TextInput } from "@astryxdesign/core/TextInput";
import { useWrite } from "@/lib/query";

const HERO_WORDS = ["velocity", "quality", "clarity"];
const ROTATE_MS = 2000; // two steps = 4 s, under the 5 s WCAG 2.2.2 limit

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
    <VStack gap={0} minHeight="100vh" width="100%">
      <HStack justify="between" align="center" padding={4} paddingInline={8} wrap="wrap" gap={2}>
        <HStack gap={1} align="center">
          <Text weight="bold" size="xl" color="accent">MoveDocs</Text>
          <Text color="secondary">· Delivery Analytics</Text>
        </HStack>
        <Text size="sm" color="secondary">Need access? Ask your administrator</Text>
      </HStack>

      <VStack gap={8} align="center" paddingInline={4} paddingBlockStart={8} paddingBlockEnd={10}>
        <VStack gap={2} align="center" maxWidth={880}>
          <Heading level={1} type="display-1" justify="center" textWrap="balance">
            Delivery you can see in <RotatingWord />
          </Heading>
          <Text type="large" color="secondary" justify="center" textWrap="balance">
            One place for velocity, review speed and quality, from commit to release.
          </Text>
        </VStack>

        <Card padding={6} width="100%" maxWidth={440} elevation="med">
          <VStack gap={3} align="stretch">
            <Heading level={2}>Sign in to continue</Heading>
            {error && <Banner status="error" title={error} />}
            <TextInput label="Email" type="email" autoComplete="username" width="100%" value={email} onChange={setEmail} onEnter={submit} />
            <TextInput label="Password" type="password" autoComplete="current-password" width="100%" value={password} onChange={setPassword} onEnter={submit} />
            <Button label="Sign in" variant="primary" isDisabled={busy || !email || !password} onClick={() => void submit()} />
          </VStack>
        </Card>

        <SamplePreview />
      </VStack>

      <VStack align="center" padding={4}>
        <Text size="xsm" color="secondary">MoveDocs Delivery Analytics</Text>
      </VStack>
    </VStack>
  );
}

/**
 * The changing word in the headline, in orange. It steps through HERO_WORDS once and stops on the last word, all
 * within 5 seconds, so it needs no pause control (WCAG 2.2.2). Still from the start when the visitor prefers
 * reduced motion.
 */
function RotatingWord() {
  const [index, setIndex] = useState(0);
  useEffect(() => {
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
    const timer = window.setInterval(() => {
      setIndex((i) => {
        const next = Math.min(i + 1, HERO_WORDS.length - 1);
        if (next === HERO_WORDS.length - 1) window.clearInterval(timer);
        return next;
      });
    }, ROTATE_MS);
    return () => window.clearInterval(timer);
  }, []);
  return <Text type="inherit" color="inherit" style={{ color: "var(--color-text-orange)" }}>{HERO_WORDS[index]}</Text>;
}

const SAMPLE_TABS = ["Velocity", "Quality", "Flow"];

/** Decorative: the numbers are made up, so the whole block is hidden from screen readers. */
function SamplePreview() {
  return (
    <VStack aria-hidden="true" gap={3} align="center" width="100%" maxWidth={960}>
      <HStack gap={4} justify="center">
        {SAMPLE_TABS.map((tab, i) => (
          <Text key={tab} weight={i === 0 ? "bold" : "medium"} color={i === 0 ? "accent" : "secondary"}>{tab}</Text>
        ))}
      </HStack>
      <Grid columns={{ minWidth: 260, max: 3 }} gap={4} width="100%">
        <Card padding={4} elevation="med">
          <VStack gap={0.5} align="start">
            <Text size="sm" color="secondary">Velocity</Text>
            <Text size="3xl" weight="bold">42 pts</Text>
            <Text size="xsm" color="secondary">Sample</Text>
          </VStack>
        </Card>
        <Card padding={4} elevation="med">
          <VStack gap={1.5} align="stretch">
            <Text size="sm" color="secondary">PR cycle time</Text>
            <ProgressBar label="Review" value={70} />
            <ProgressBar label="Merge" value={45} />
            <ProgressBar label="Deploy" value={25} />
            <Text size="xsm" color="secondary">Sample</Text>
          </VStack>
        </Card>
        <Card padding={4} elevation="med">
          <VStack gap={1.5} align="start">
            <Text size="sm" color="secondary">QA escape rate</Text>
            <Card padding={1.5} variant="muted">
              <Text weight="semibold">3.1% escaped</Text>
            </Card>
            <Text size="xsm" color="secondary">Sample</Text>
          </VStack>
        </Card>
      </Grid>
    </VStack>
  );
}
