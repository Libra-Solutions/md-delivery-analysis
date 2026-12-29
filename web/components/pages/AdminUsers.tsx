"use client";

import { useState } from "react";
import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { Heading } from "@astryxdesign/core/Heading";
import { HStack, VStack } from "@astryxdesign/core/Stack";
import { Table } from "@astryxdesign/core/Table";
import { Text } from "@astryxdesign/core/Text";
import { Selector } from "@astryxdesign/core/Selector";
import { TextInput } from "@astryxdesign/core/TextInput";
import { useApi, useWrite } from "@/lib/query";

type User = {
  email: string; is_admin: boolean; must_change_password: boolean;
  created_at: string; last_login_at: string | null;
  role?: Role;
};
type Role = "admin" | "viewer_all" | "viewer_qa" | "viewer_delivery";
const ROLE_OPTIONS = [
  { value: "admin", label: "Admin" },
  { value: "viewer_all", label: "Viewer – All" },
  { value: "viewer_qa", label: "Viewer – QA" },
  { value: "viewer_delivery", label: "Viewer – Delivery" },
];
const roleOf = (u: User): Role => u.role ?? (u.is_admin ? "admin" : "viewer_all");
type Issued = { email: string; password: string };

const fail = (e: unknown) => (e instanceof Error ? e.message : String(e));

export function AdminUsersView() {
  const users = useApi("/api/admin/users");
  const me = useApi("/api/auth/me").data as { email?: string } | undefined;
  const myEmail = (me?.email ?? "").toLowerCase();
  const write = useWrite();
  const [role, setRole] = useState<Role>("viewer_all");
  const [email, setEmail] = useState("");
  const [issued, setIssued] = useState<Issued | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const list = ((users.data as { users?: User[] } | undefined)?.users) ?? [];
  const reload = () => users.refetch?.();

  const run = async (action: () => Promise<void>) => {
    setError(null);
    setNotice(null);
    try {
      await action();
      await reload();
    } catch (e) {
      setError(fail(e));
    }
  };

  const add = () =>
    run(async () => {
      const result = (await write("/api/admin/users", "POST", { email: email.trim(), role })) as Issued;
      setIssued(result);
      setEmail("");
    });

  const changeRole = (u: User, next: string) =>
    run(async () => {
      await write(`/api/admin/users/${encodeURIComponent(u.email)}/role`, "PUT", { role: next });
      setNotice(`Changed the role of ${u.email}.`);
    });

  const reset = (u: User) => {
    if (!window.confirm(`Reset the password for ${u.email}? They will be signed out.`)) return;
    void run(async () => {
      setIssued((await write(`/api/admin/users/${encodeURIComponent(u.email)}/reset`, "POST")) as Issued);
    });
  };

  const remove = (u: User) => {
    if (!window.confirm(`Remove ${u.email}? They will no longer be able to sign in.`)) return;
    void run(async () => {
      await write(`/api/admin/users/${encodeURIComponent(u.email)}`, "DELETE");
      setNotice(`Removed ${u.email}.`);
    });
  };

  const columns = [
    { key: "email", header: "Email" },
    {
      key: "role",
      header: "Role",
      renderCell: (u: User) =>
        u.email.toLowerCase() === myEmail ? (
          <Text as="span">{ROLE_OPTIONS.find((o) => o.value === roleOf(u))?.label}</Text>
        ) : (
          <Selector label={`Role for ${u.email}`} options={ROLE_OPTIONS} value={roleOf(u)} onChange={(v) => void changeRole(u, v)} />
        ),
    },
    { key: "must", header: "Must change password", renderCell: (u: User) => (u.must_change_password ? "Yes" : "No") },
    { key: "last", header: "Last sign-in", renderCell: (u: User) => (u.last_login_at ? u.last_login_at.slice(0, 16).replace("T", " ") : "Never") },
    {
      key: "actions",
      header: "",
      renderCell: (u: User) =>
        u.is_admin ? null : (
          <HStack gap={1}>
            <Button label="Reset password" variant="secondary" onClick={() => reset(u)} />
            <Button label="Remove" variant="secondary" onClick={() => remove(u)} />
          </HStack>
        ),
    },
  ];

  return (
    <VStack gap={3} align="stretch">
      <Heading level={1}>Users</Heading>
      <Text type="supporting" as="p">Only people on this list can sign in.</Text>
      {error && <Banner status="error" title={error} isDismissable onDismiss={() => setError(null)} />}
      {notice && <Banner status="success" title={notice} isDismissable onDismiss={() => setNotice(null)} />}
      {issued && (
        <Banner
          status="warning"
          title={`One-time password for ${issued.email}: ${issued.password}`}
          description="Shown once. Give it to the person; they must change it when they first sign in."
          isDismissable
          onDismiss={() => setIssued(null)}
        />
      )}
      <HStack gap={2} align="end" wrap="wrap">
        <TextInput label="Email" type="email" width={360} value={email} onChange={setEmail} onEnter={add} />
        <Selector label="Role" options={ROLE_OPTIONS} value={role} onChange={(v) => setRole(v as Role)} />
        <Button label="Add user" variant="primary" isDisabled={!email.trim()} onClick={() => void add()} />
      </HStack>
      <Table data={list} columns={columns} idKey="email" emptyState={<Text type="supporting" as="p">No users yet.</Text>} />
    </VStack>
  );
}
