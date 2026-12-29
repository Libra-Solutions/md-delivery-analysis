import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { TicketList } from "./TicketList";
import type { ReleasesData } from "./types";

const data = {
  browse_url: "https://keyjira.atlassian.net/browse/",
  defects: [{ key: "MD-9", summary: "Save fails", status: "Done", created: "2026-11-21", origin: "MoveDocs", warranty: "Yes", sp: 2, release: "3.41.1", major: "3.41.0" }],
  caught: [
    { key: "MD-1", summary: "Bug in upload", status: "Done", major: "3.40.0", via: "MD-600", link_type: "Block" },
    { key: "MD-1", summary: "Bug in upload", status: "Done", major: "3.41.0", via: "MD-700", link_type: "Relates" },
  ],
} as unknown as ReleasesData;

afterEach(cleanup);

describe("TicketList", () => {
  it("defect_row_has_jira_link_and_origin_sp", () => {
    render(<TicketList drill={{ title: "3.41.1 defects", kind: "defects", keys: ["MD-9"] }} data={data} onClose={() => {}} />);
    const a = screen.getByRole("link", { name: "MD-9" });
    expect(a.getAttribute("href")).toBe("https://keyjira.atlassian.net/browse/MD-9");
    expect(a.getAttribute("target")).toBe("_blank");
    expect(a.getAttribute("rel")).toContain("noopener");
    expect(screen.getByText("Save fails")).toBeTruthy();
    expect(screen.getByText("MoveDocs · SP 2")).toBeTruthy();
    expect(screen.getByText("3.41.1 defects")).toBeTruthy();
    expect(screen.getByText("1 tickets")).toBeTruthy();
  });

  it("caught_row_shows_via_and_link_type", () => {
    render(<TicketList drill={{ title: "Caught", kind: "caught", keys: ["MD-1"] }} data={data} onClose={() => {}} />);
    expect(screen.getByText("via MD-700 · Relates")).toBeTruthy();
    expect(screen.getByText("Bug in upload")).toBeTruthy();
  });

  it("missing_keys_listed_with_key_only", () => {
    render(<TicketList drill={{ title: "T", kind: "defects", keys: ["MD-9", "MD-404"] }} data={data} onClose={() => {}} />);
    expect(screen.getByRole("link", { name: "MD-404" }).getAttribute("href")).toBe("https://keyjira.atlassian.net/browse/MD-404");
    expect(screen.getByText("2 tickets")).toBeTruthy();
  });

  it("close_calls_back", () => {
    const onClose = vi.fn();
    render(<TicketList drill={{ title: "T", kind: "defects", keys: [] }} data={data} onClose={onClose} />);
    screen.getAllByRole("button", { name: "Close" }).forEach((b) => fireEvent.click(b));
    expect(onClose).toHaveBeenCalled();
  });

  it("caught_in_two_majors_shows_each_majors_tracker", () => {
    render(
      <TicketList
        drill={{ title: "Total", kind: "caught", keys: ["MD-1", "MD-1"], majors: ["3.40.0", "3.41.0"] }}
        data={data}
        onClose={() => {}}
      />,
    );
    expect(screen.getByText("via MD-600 · Block")).toBeTruthy();
    expect(screen.getByText("via MD-700 · Relates")).toBeTruthy();
    expect(screen.getByText("2 tickets")).toBeTruthy();
  });

  it("is_the_qa_detail_scroll_target", () => {
    const { container } = render(<TicketList drill={{ title: "T", kind: "defects", keys: ["MD-9"] }} data={data} onClose={() => {}} />);
    expect(container.querySelector("#qa-detail")).not.toBeNull();
  });
});
