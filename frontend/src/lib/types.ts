// Hand-mirrored from backend/models/briefing.py — keep both in sync in one edit.

export interface SourceLink {
  title: string;
  url: string;
  outlet: string;
  verified?: boolean;
  grounded?: boolean;
}

export interface Story {
  id: string;
  section: string;
  rank: number | null;
  headline: string;
  location: string;
  classification: string[];
  importance: number | null;
  podcast_potential: number | null;
  what_happened: string;
  why_it_matters: string;
  podcast_angle: string;
  questions: string[];
  original_date: string;
  what_is_new: string;
  previously_known: string;
  unresolved: string;
  watch_next: string;
  sources: SourceLink[];
  is_candidate: boolean;
  is_excluded: boolean;
  is_positive: boolean;
  notes: string;
}

export interface Trend {
  title: string;
  why_it_matters: string;
  evidence: string[];
  missing_evidence: string[];
  watch_next: string;
}

export interface PodcastIdea {
  working_title: string;
  central_question: string;
  why_worth_exploring: string;
  supporting_stories: string[];
  research_needed: string[];
  potential_guests: string[];
}

export interface Briefing {
  id: string;
  date: string;
  generated_at: string;
  status: string;
  model: string;
  editor_note: string;
  stories: Story[];
  trends: Trend[];
  podcast_ideas: PodcastIdea[];
  source_log: SourceLink[];
  error: string;
}

export interface BriefingSummary {
  date: string;
  generated_at: string;
  status: string;
  story_count: number;
  big_three: string[];
}

export interface RunStatus {
  running: boolean;
  date: string;
  started_at: string | null;
  finished_at: string | null;
  message: string;
  last_error: string;
}

export interface CandidateStory {
  date: string;
  story: Story;
}

export interface CandidateRef {
  date: string;
  story_id: string;
}

export interface DeskConfig {
  recipients: string[];
  watch_terms: string[];
  script_length: string;
  auto_lock_minutes: number;
  auto_thank_on_use: boolean;
  hide_unverified_sources: boolean;
  support_segment: string;
  support_default_on: boolean;
  timezone: string;
  daily_hour: number;
  daily_minute: number;
  weekly_dow: number;
  weekly_hour: number;
  weekly_minute: number;
}

export interface RunLogEntry {
  id: string;
  kind: string;
  trigger: string;
  status: string;
  label: string;
  detail: string;
  started_at: string;
  finished_at: string;
}

export interface NextRuns {
  daily_next: string;
  weekly_next: string;
}

// Mirrors backend/models/config.py DeliveryFailure / DigestSendResult.
export interface DeliveryFailure {
  email: string;
  error: string;
}

export interface DigestSendResult {
  date: string;
  admin_sent: number;
  admin_failed: number;
  sub_sent: number;
  sub_failed: number;
  failures: DeliveryFailure[];
}

export interface User {
  id: string;
  email: string;
  role: string;
  created_at: string;
}

export interface AuthState {
  authenticated: boolean;
  user: User | null;
}

export interface ExportArchive {
  format: string;
  version: number;
  exported_at: string;
  db_name: string;
  counts: Record<string, number>;
  collections: Record<string, unknown[]>;
}

export interface ImportResult {
  mode: string;
  integrity_ok: boolean;
  results: Record<string, { in_archive: number; loaded: number; failed: number; actual: number; match: boolean }>;
}

export interface ImportPreview {
  mode: string;
  dry_run: boolean;
  results: Record<
    string,
    { in_archive: number; existing: number; to_add: number; to_update: number; to_delete: number; resulting: number }
  >;
}

export interface CreatedUser {
  user: User;
  temp_password: string;
}

export interface Contributor {
  name: string;
  email: string;
  submitted_at: string;
}

export interface StorySubmission {
  id: string;
  url: string;
  title: string;
  name: string;
  email: string;
  status: string; // new | used | archived | rejected | merged
  thanked: boolean;
  note: string;
  used_in: string | null;
  used_ref: string | null;
  contributors: Contributor[];
  merged_into: string | null;
  submitted_at: string;
  updated_at: string | null;
}

export interface PublicConfig {
  turnstile_site_key: string | null;
  turnstile_enabled: boolean;
}

export interface Subscriber {
  email: string;
  active: boolean;
  subscribed_at: string | null;
}

export interface EpisodeStory {
  story: string;
  location: string;
  classification: string[];
  importance: number | null;
  podcast_potential: number | null;
  estimated_minutes: number | null;
  why_it_made_the_cut: string;
  what_happened_during_week: string;
  what_remains_unresolved: string;
  why_it_matters: string;
  key_dates?: string;
  sources: SourceLink[];
}

export interface FactCheckIssue {
  claim: string;
  problem: string;
  source_id?: string;
  suggested_fix?: string;
  severity?: string;
  fixed?: boolean;
}

export interface EpisodeRevision {
  id: string;
  at: string;
  feedback: string;
  notes: string;
}

export interface ProducerPlan {
  plan: string;
  is_default: boolean;
  default_plan: string;
}

export interface NotSelectedStory {
  story: string;
  location: string;
  why_considered: string;
  why_not_selected: string;
}

export interface LookAheadItem {
  label: string;
  date: string;
}

export interface WeeklyEpisode {
  id: string;
  week_of: string;
  week_start: string;
  week_end: string;
  generated_at: string;
  status: string;
  model: string;
  editorial_summary: string;
  selected_stories: EpisodeStory[];
  not_selected: NotSelectedStory[];
  look_ahead: LookAheadItem[];
  recording_script: string;
  chapters: string[];
  support_included: boolean;
  source_log: SourceLink[];
  episode_links: SourceLink[];
  fact_check?: FactCheckIssue[];
  plan_is_custom?: boolean;
  last_revision_notes?: string;
  revision_count?: number;
  error: string;
}

export interface EpisodeSummary {
  week_of: string;
  week_start: string;
  week_end: string;
  generated_at: string;
  status: string;
  story_count: number;
  selected_headlines: string[];
}

export interface ProduceStatus {
  running: boolean;
  week_of: string;
  started_at: string | null;
  finished_at: string | null;
  message: string;
  last_error: string;
}

export const SECTION_LABELS: Record<string, string> = {
  big_three: "The Big Three",
  other: "Other Significant Stories",
  developing: "Developing Stories",
  state_policy: "State Policy & Politics",
  k12: "K–12 Education",
  higher_ed: "Higher Education",
};

export const SECTION_ORDER = [
  "big_three",
  "other",
  "developing",
  "state_policy",
  "k12",
  "higher_ed",
];

export interface SetupStatus {
  needs_setup: boolean;
}

export interface VersionInfo {
  current: string;
  latest: string | null;
  update_available: boolean;
  checked_at: string | null;
  error: string | null;
  current_commit?: string | null;
  latest_commit?: string | null;
  behind_by?: number;
  changes?: string[];
  unknown_build?: boolean;
}

export interface SelfUpdateStatus {
  state: string; // idle | queued | running | success | failed
  message: string | null;
  pending: boolean;
  available: boolean;
  watcher_alive: boolean;
  requested_at: string | null;
  requested_by: string | null;
  started_at: string | null;
  finished_at: string | null;
  revision_before: string | null;
  revision_after: string | null;
}

export interface SelfUpdateResult extends SelfUpdateStatus {
  queued: boolean;
  already: boolean;
}

export interface Integrations {
  llm_provider: string;
  llm_model: string;
  gemini_api_key_set: boolean;
  openai_api_key_set: boolean;
  gemini_api_key_mask: string;
  openai_api_key_mask: string;
  email_provider: string;
  email_from: string;
  public_url: string;
  site_url: string;
  deploy_hook_set: boolean;
  deploy_hook_mask: string;
  publish_token_set: boolean;
  email_from_name: string;
  email_reply_to: string;
  resend_api_key_set: boolean;
  resend_api_key_mask: string;
  smtp_host: string;
  smtp_port: number;
  smtp_username: string;
  smtp_password_set: boolean;
  smtp_starttls: boolean;
  turnstile_site_key: string;
  turnstile_secret_key_set: boolean;
  runs_enabled: boolean;
  digests_enabled: boolean;
}

export interface BackupPreset {
  id: string;
  label: string;
  endpoint: string;
  region: string;
  style: string;
  hint: string;
}

export interface BackupLogEntry {
  id: string;
  at: string;
  trigger: string;
  status: string;
  key: string;
  size: number;
  pruned: number;
  error: string;
}

export interface BackupConfig {
  enabled: boolean;
  endpoint_url: string;
  region: string;
  bucket: string;
  prefix: string;
  addressing_style: string;
  access_key_id_mask: string;
  secret_access_key_set: boolean;
  frequency: "hours" | "daily" | "weekly";
  every_hours: number;
  hour: number;
  minute: number;
  dow: number;
  keep_last: number;
  keep_days: number;
  configured: boolean;
  next_run: string | null;
  last: BackupLogEntry | null;
  presets: BackupPreset[];
}

export interface RemoteBackup {
  key: string;
  size: number;
  at: string;
}

export interface SiteStoreConfig {
  enabled: boolean;
  bucket: string;
  prefix: string;
  endpoint_url: string;
  region: string;
  access_key_id_mask: string;
  secret_access_key_set: boolean;
  using_backup_keys: boolean;
  endpoint_effective: string;
  credentials_ready: boolean;
  configured: boolean;
  object_key: string;
  last: { at: string; ok: boolean; count?: number; size?: number; error?: string; trigger?: string } | null;
}

export interface IntakeConfig {
  enabled: boolean;
  account_id: string;
  account_id_effective: string;
  database_id: string;
  api_token_set: boolean;
  ready: boolean;
  last: { at: string; ok: boolean; imported?: number; ignored?: number; waiting?: number; error?: string; trigger?: string } | null;
}
