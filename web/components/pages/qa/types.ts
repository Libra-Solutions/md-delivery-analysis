export type ReleaseRow = {
  name: string;
  major: string;
  date: string;
  window_start: string;
  window_end: string | null;
  current: boolean;
  defects: number;
  defect_keys: string[];
  sp: number;
};

export type MajorRow = {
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
  escaped: number;
  rate: number | null;
  band: "red" | "amber" | "green" | null;
};

export type DefectRow = {
  key: string;
  summary: string;
  status: string;
  created: string;
  origin: string;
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
  today: string;
  as_of: string | null;
  browse_url: string;
  releases: ReleaseRow[];
  majors: MajorRow[];
  totals: Totals;
  defects: DefectRow[];
  caught: CaughtRow[];
  before_first_window: string[];
};

export type Drill = { title: string; kind: "defects" | "caught"; keys: string[] };
