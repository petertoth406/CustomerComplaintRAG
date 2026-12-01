export interface SearchTestCase {
  id: string;
  topic: string;
  question: string;
  expected_answer_points: string[];
  reference_answer: string;
  source_documents: { document_id: string }[];
}

export interface SearchTestSet {
  schema_version: number;
  language: string;
  purpose: string;
  cases: SearchTestCase[];
}

export interface ChunkConfiguration {
  id: string;
  strategy: string;
  max_tokens: number | null;
  overlap_tokens: number;
  [key: string]: unknown;
}

export interface SearchHit {
  rank: number;
  document_id: string;
  chunk_id: string;
  text: string;
  source_url: string;
  distance: number;
  token_count: number;
  [key: string]: unknown;
}

export interface SearchResponse {
  query: string;
  chunk_config_id: string;
  results: SearchHit[];
}

export interface SearchResult {
  case_id: string;
  chunk_config_id: string;
  started_at: string;
  status: 'ok' | 'error';
  request: { query: string; chunk_config_id: string; top_k: number };
  response: SearchResponse | null;
  first_source_rank: number | null;
  error: string | null;
}

export interface ConfigurationSummary {
  chunk_config_id: string;
  completed: number;
  successful: number;
  errors: number;
  source_hits: number;
  hit_at_k: number | null;
  mrr_at_k: number | null;
}

export interface SearchRun {
  schema_version: number;
  started_at: string;
  finished_at: string | null;
  status: 'running' | 'completed' | 'stopped';
  evaluated_top_k: number;
  metric_scope: string;
  test_set: SearchTestSet;
  configurations: ChunkConfiguration[];
  results: SearchResult[];
}

export interface SourceConversation {
  document_id: string;
  source_url: string;
  messages: { type: 'complaint' | 'answer' | 'answer_reference'; text: string }[];
}

export interface DocumentState {
  loading: boolean;
  document?: SourceConversation;
  error?: string;
}
