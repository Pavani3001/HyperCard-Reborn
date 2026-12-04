export type CardType = "concept" | "paper" | "algorithm" | "dataset" | "finding" | "entity" | "question" | "note";
export const CARD_TYPES: CardType[] = ["concept", "paper", "algorithm", "dataset", "finding", "entity", "question", "note"];

export const TYPE_COLOR: Record<string, string> = {
  concept: "#6366f1",
  paper: "#0ea5e9",
  algorithm: "#f59e0b",
  dataset: "#10b981",
  finding: "#ef4444",
  entity: "#8b5cf6",
  question: "#ec4899",
  note: "#64748b",
};

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}
export interface Stack {
  id: number;
  name: string;
  description: string;
  color: string;
  card_count: number;
  document_count: number;
  created_at: string;
}
export interface Card {
  id: number;
  stack_id: number;
  document_id: number | null;
  title: string;
  summary: string;
  card_type: CardType;
  keywords: string[];
  generated_by: string;
  version: number;
  created_at: string;
  updated_at: string;
  source_count: number;
}
export interface Source {
  id: number;
  document_id: number | null;
  document_name: string;
  page: number | null;
  quote: string;
}
export interface Rel {
  id: number;
  source_card_id: number;
  target_card_id: number;
  label: string;
  status: "suggested" | "approved" | "rejected";
  origin: "manual" | "ai";
  evidence: string;
  evidence_document_id: number | null;
  evidence_page: number | null;
  confidence: number | null;
  source_title: string;
  target_title: string;
}
export interface CardDetail extends Card {
  content: string;
  data: Record<string, unknown>;
  sources: Source[];
  relationships: Rel[];
  prev_id: number | null;
  next_id: number | null;
  position_in_stack: number;
  stack_size: number;
}
export interface Version {
  id: number;
  version: number;
  change_note: string;
  created_at: string;
  snapshot: Record<string, unknown>;
}
export interface Doc {
  id: number;
  stack_id: number | null;
  filename: string;
  file_type: string;
  size_bytes: number;
  status: "uploaded" | "processing" | "processed" | "failed";
  error: string | null;
  page_count: number | null;
  char_count: number;
  summary: string;
  generated_by: string;
  keywords: string[];
  entities: { name: string; count: number }[];
  card_count: number;
  created_at: string;
  processed_at: string | null;
}
export interface Chunk {
  id: number;
  idx: number;
  page: number | null;
  text: string;
}
export interface Citation {
  n: number;
  kind: "passage" | "card" | "relationship" | "document";
  title: string;
  quote: string;
  card_id?: number | null;
  document_id?: number | null;
  document_name?: string;
  page?: number | null;
}
export interface Message {
  id: number;
  role: "user" | "assistant";
  content: string;
  citations: Citation[];
  mode: string;
  answered: boolean;
  created_at: string;
}
export interface Conversation {
  id: number;
  title: string;
  created_at: string;
}
export interface ParamRule {
  type: "int" | "str";
  default: number | string;
  min?: number;
  max?: number;
  max_len?: number;
  description: string;
}
export interface ActionSpec {
  key: string;
  name: string;
  description: string;
  min_cards: number;
  max_cards: number;
  params: Record<string, ParamRule>;
}
export interface Execution {
  id: number;
  action_key: string;
  action_name: string;
  card_ids: number[];
  params: Record<string, unknown>;
  status: "pending_approval" | "running" | "succeeded" | "failed" | "rejected";
  result: { title: string; format: string; output: string; data: Record<string, unknown> } | null;
  error: string | null;
  created_at: string;
  approved_at: string | null;
  finished_at: string | null;
  duration_ms: number | null;
}
export interface Activity {
  id: number;
  kind: string;
  event: string;
  entity_id: number | null;
  message: string;
  meta: Record<string, unknown>;
  created_at: string;
}
export interface LlmStatus {
  mode: string;
  llm_enabled: boolean;
  note: string;
}
export interface Dashboard {
  stacks: number;
  cards: number;
  documents: number;
  relationships: number;
  pending_reviews: number;
  executions: number;
  cards_by_type: Record<string, number>;
  documents_by_status: Record<string, number>;
  recent_activity: Activity[];
  llm: LlmStatus;
}
export interface GraphNode {
  id: number;
  title: string;
  card_type: CardType;
  summary: string;
  stack_id: number;
  source_count: number;
}
export interface GraphEdge {
  id: number;
  source: number;
  target: number;
  label: string;
  status: "suggested" | "approved";
  origin: string;
  evidence: string;
  evidence_page: number | null;
  confidence: number | null;
}
export interface Conflict {
  card_a: number;
  card_b: number;
  title_a: string;
  title_b: string;
  summary_a: string;
  summary_b: string;
  similarity: number;
  reasons: string[];
  status: string;
}
