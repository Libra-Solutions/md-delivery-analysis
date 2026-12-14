"use client";

import NextLink from "next/link";
import { useState } from "react";
import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { Heading } from "@astryxdesign/core/Heading";
import { Link } from "@astryxdesign/core/Link";
import { HStack, VStack } from "@astryxdesign/core/Stack";
import { Text } from "@astryxdesign/core/Text";
import { useApi, useWrite } from "@/lib/query";
import { signOut as endSession } from "@/lib/session";

export function DeniedView() {
  const write = useWrite();
  const me = useApi("/api/auth/me").data as { role?: string | null } | undefined;
  const isQa = me?.role === "viewer_qa";
  const [error, setError] = useState<string | null>(null);
  const signOut = async () => {
    setError(null);
    try {
      await endSession(write);
    } catch (e) {
      setError("Sign out failed, try again: " + (e instanceof Error ? e.message : String(e)));
    }
  };
  return (
    <VStack gap={3} align="start">
      <Heading level={1}>Not authorised</Heading>
      {error && <Banner status="error" title={error} />}
      <Text as="p">Your account is not authorised to view this page.</Text>
      <HStack gap={3} align="center">
        <Link as={NextLink} href={isQa ? "/qa" : "/"}>{isQa ? "Back to QA" : "Back to the dashboard"}</Link>
        <Button label="Sign out" variant="secondary" onClick={() => void signOut()} />
      </HStack>
    </VStack>
  );
}
