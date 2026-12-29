/** Defects, SP and per-origin counts for one window, all worked out by the server. */
export type WindowSummary = {
  defects: number;
  defect_keys: string[];
  sp: number;
  by_origin: Record<string, number>;
};

export type ReleaseRow = WindowSummary & {
  name: string;
  /** The family it is shown under: the latest X.Y.0 released on or before it. */
  major: string;
  date: string;
  window_start: string;
  window_end: string | null;
  current: boolean;
};

export type FamilyRow = WindowSummary & { major: string; releases: string[]; current: boolean };

export type MajorRow = WindowSummary & {
  major: string;
  window_start: string;
  window_end: string | null;
  current: boolean;
  trackers: string[];
  caught: number;
  caught_keys: string[];
  escaped: number;
  escaped_keys: string[];
  warranty_yes: number;
  warranty_yes_keys: string[];
  pending: number;
  pending_keys: string[];
  rate: number | null;
  band: "red" | "amber" | "green" | null;
};

export type Totals = {
  caught: number;
  caught_keys: string[];
  /** The major of each entry in caught_keys (a ticket can be caught in more than one major). */
  caught_majors: string[];
  escaped: number;
  escaped_keys: string[];
  warranty_yes: number;
  warranty_yes_keys: string[];
  pending: number;
  pending_keys: string[];
  majors_tracked: number;
  rate: number | null;
  band: "red" | "amber" | "green" | null;
};

export type Top = { name: string; defects: number; defect_keys: string[]; current: boolean };

export type Kpis = {
  total: number;
  total_keys: string[];
  sp: number;
  sp_per_defect: number | null;
  movedocs: number;
  movedocs_keys: string[];
  movedocs_share: number | null;
  c3: number;
  c3_keys: string[];
  c3_share: number | null;
  top: Top | null;
};

/** KPIs and tallies over the defects one grouping places: every release (top level) or majors only. */
export type GroupingView = {
  kpis: Kpis;
  by_origin: Tally[];
  other_origins: string[];
  by_status: Tally[];
  before_first_window: string[];
};

export type Tally = { name: string; count: number; keys: string[] };

export type DefectRow = {
  key: string;
  summary: string;
  status: string;
  created: string;
  origin: string;
  origin_group: string;
  warranty: string | null;
  sp: number | null;
  release: string | null;
  major: string | null;
};

export type CaughtRow = {
  key: string;
  summary: string;
  status: string;
  major: string;
  via: string;
  link_type: string;
};

export type ReleasesData = {
  project: string;
  year_start: string;
  today: string;
  as_of: string | null;
  browse_url: string;
  origin_groups: string[];
  releases: ReleaseRow[];
  families: FamilyRow[];
  majors: MajorRow[];
  totals: Totals;
  kpis: Kpis;
  by_origin: Tally[];
  other_origins: string[];
  by_status: Tally[];
  major_view: GroupingView;
  defects: DefectRow[];
  caught: CaughtRow[];
  before_first_window: string[];
};

/** A drill-down list. For caught tickets, `majors[i]` is the major `keys[i]` was caught in. */
export type Drill = { title: string; kind: "defects" | "caught"; keys: string[]; majors?: string[] };
