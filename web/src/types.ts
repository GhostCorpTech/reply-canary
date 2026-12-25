export type Resource = {
  mode: "offline" | "live" | "disabled";
  remaining: number;
  per_day: number;
  deadline_s: number;
  models: { control: string; swap: string } | null;
};
export type Spec = {
  system: "keep" | "drop" | "append" | "replace";
  percent: number;
  prompt: string;
  swap_model: boolean;
  truncate_context: boolean;
};
export type Metric = {
  up: number;
  down: number;
  observed: number;
  ties: number;
  e: number;
  contribution: number;
};
export type Arm = {
  text: string;
  error?: string;
  marker?: boolean;
  task?: boolean;
  ms: number;
  tokens?: number;
  clipped: boolean;
};
export type Sample = {
  family: string;
  slot: number;
  request: string;
  expected: string;
  control_system: string;
  requests: { A: string; B: string };
  arms: { A: Arm; B: Arm };
};
export type Decision = {
  evidence_source: string;
  reason: string;
  verdict: string;
  signals: Record<string, Metric>;
  pairs: number;
  stop: { history: number[]; e: number; first: string[] };
  cost: {
    total_usd: string | null;
    unknown_calls: number;
    known_nano_usd: number;
    held_nano_usd: number;
  };
  calls: { A: number; B: number };
  provider_errors: Record<string, Record<string, number>>;
  refund: boolean;
};
export type Truth = {
  slots: { slot: number; modified: boolean; operations: string[] }[];
  counts: {
    modified: number;
    sent: number;
    valid_pair: number;
    selected: number;
    eligible: number;
  };
  scenario: Omit<Spec, "prompt">;
};

export type Score = {
  e: number;
  signals: Record<string, Metric>;
  history: number[];
  pairs: number;
};
export type Result = {
  rows: Sample[];
  score?: Score;
  decision?: Decision;
  truth?: Truth;
};
