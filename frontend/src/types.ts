export type Page =
  | "schedule"
  | "proposed"
  | "account"
  | "monthly"
  | "annual"
  | "personnel"
  | "settings"
  | "overtime"
  | "reports"
  | "history";
export type Workflow =
  | "annual"
  | "year_balance"
  | "replan"
  | "repair"
  | "tet_repair";
export type Code = "1" | "2" | "3" | "T" | "CT" | "DT" | "BKD" | "OFF";
export type Roster = Record<string, Record<string, Code>>;
export interface User {
  id: number;
  username: string;
  name: string;
  role: "admin" | "employee" | "viewer";
  employee_id: number | null;
}
export interface Person {
  email?: string;
  job_title?: string;
  notify_all_swaps?: boolean;
  standalone?: boolean;
  id: number;
  employee_id?: number;
  name: string;
  role: "SHIFT" | "ADMIN" | "INACTIVE";
  leader: boolean;
  can_night: boolean;
  can_morning: boolean;
  can_afternoon: boolean;
  admin_support: boolean;
  admin_holiday_support: boolean;
  starts_on?: string;
  ends_before?: string | null;
}
export interface Registration {
  note: string;
  updated_by: string;
  updated_at: string;
  day: string;
  employee_id: number;
  code: Code | null;
}
export interface MonthState {
  operation_revision: number;
  can_withdraw: boolean;
  current: number | null;
  source_job: number | null;
  month: string;
  draft_id: number | null;
  draft_source_id: number | null;
  draft_job_id: number | null;
  published_id: number | null;
  visible_id: number | null;
  visible_kind: string;
  visible_status: string;
  repair_status: string;
  request_generation: number;
  planned?: boolean;
  registration_count?: number;
}
export interface Statistics {
  month?: string;
  employee_id: number;
  name: string;
  basic_work: number;
  standard_work: number | null;
  holiday_work: number;
  past_work: number;
  future_work: number;
  counts: Record<string, number>;
  shift_ot_minutes: number;
  task_ot_minutes: number;
  q: number;
  quota_complete?: boolean;
}
export interface MonthView {
  changed?: Record<
    string,
    { old: string; actor: string; stamp: string | null }
  >;
  checks?: Checks;
  draft_ready: boolean;
  repair_job_id?: number | null;
  registrations_changed?: boolean;
  year: number;
  month: string;
  version_id: number | null;
  kind: string;
  status: string;
  demo: boolean;
  days: {
    date: string;
    day: number;
    weekday: number;
    holiday: string | null;
    staffing?: { minimum: number; exact: number | null; leaders: number }[];
  }[];
  employees: Person[];
  schedule: Roster;
  before: Roster;
  registrations: Registration[];
  statistics: Statistics[];
  before_statistics?: Statistics[];
  state: MonthState;
  generation: number;
  statistics_warning?: string;
}
export interface Revision {
  id: number;
  year: number;
  workflow: string;
  name: string;
  created_at: string;
  created_by: string;
}
export interface YearSummary {
  year: number;
  demo: boolean;
  generation: number;
  base_revision_id: number | null;
  current_revision_id: number | null;
  months: MonthState[];
  revisions: Revision[];
}
export interface Job {
  id: number;
  workflow: Workflow;
  year: number;
  month: string | null;
  status: string;
  actor: string;
  created_at: string;
  finished_at: string | null;
  result_id: number | null;
  applied: boolean;
  log?: string;
  report?: {
    validation?: { valid: boolean };
    changed_cells?: number;
    changed_months?: string[];
    solver_status?: string;
    message?: string;
    objective_order?: string[];
    target_status?: string;
    limits?: { edit_limit?: number | null };
    parameters?: Record<string, number | boolean>;
    solver_version?: string;
    selected_seed?: string;
    random_seed?: number;
    baseline_hash?: string;
    stages?: {
      name: string;
      label: string;
      scope: string;
      status: string;
      seconds: number;
      before?: number | null;
      after?: number | null;
    }[];
  };
}
export interface PersonnelData {
  people: Person[];
  pending: {
    id: number;
    effective_from: string;
    person: Person & { employee_id: number };
  }[];
  accounts: (User & { active: number })[];
}
export interface ExtraTask {
  employee_name: string | null;
  id: number | null;
  employee_id: number;
  day: string;
  minutes: number;
  description: string;
  status: string;
  created_by?: string;
}
export interface WorkflowConfig {
  defaults: { order: string[]; parameters: Record<string, number | boolean> };
  parameters: Record<string, number | boolean>;
  order: string[];
  available: { id: string; name: string; description: string }[];
  limits: Record<string, [number, number] | null>;
}
export interface CalendarConfig {
  holidays: { day: string; name: string }[];
  core_days: string[];
  rules: Record<string, unknown>;
}

export type Channel = "official" | "proposed";
export type Mode = "block" | "warn" | "off";
export type OpRules = Record<string, Mode | number | null>;
export interface CheckRow {
  label: string;
  rule: string;
  shift: number;
}
export interface Policy {
  revision: number;
  official: OpRules;
  proposed: OpRules;
  confirm_swaps: boolean;
}
export interface Checks {
  rows: CheckRow[];
  issues: {
    day: string;
    shift: number;
    rule: string;
    level: "block" | "warn";
    message: string;
  }[];
  counts: Record<string, number[]>;
  rules: OpRules;
}
export interface PickedCell {
  day: string;
  employee_id: number;
}
export interface Change extends PickedCell {
  old_note?: string;
  note?: string;
  old: string;
  code: string;
}
export interface Preview {
  changes: Change[];
  checks: Checks;
  waiting?: number[];
}
export interface OpEvent {
  id: number;
  epoch: number;
  actor: string;
  action: string;
  stamp: string;
  changes: Change[];
  filename?: string;
}
export interface Board extends MonthView {
  swappable: string[];
  alternatives: Record<string, Record<string, string>>;
  notes?: Record<string, string>;
  revision: number;
  epoch: number;
  temporary: boolean;
  imported: boolean;
  published: boolean;
  opened: boolean;
  stale: boolean;
  deadline?: string;
  history: OpEvent[];
  pending: {
    id: number;
    actor: string;
    stamp: string;
    changes: Change[];
    waiting: number[];
  }[];
  confirm: boolean;
  today: string;
}
export interface Index {
  latest: string | null;
  stamp: number;
  today: string;
  months: {
    month: string;
    live: boolean;
    opened: boolean;
    deadline: string | null;
    revision: number;
  }[];
}
