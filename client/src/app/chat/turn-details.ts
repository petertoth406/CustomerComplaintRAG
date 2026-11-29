import { DatePipe, DecimalPipe } from '@angular/common';
import { HttpClient } from '@angular/common/http';
import { Component, ElementRef, inject, signal, viewChild } from '@angular/core';
import { firstValueFrom } from 'rxjs';

interface SearchHit {
  rank: number;
  document_id: string;
  chunk_id: string;
  distance: number;
  outcome: string;
  text: string;
}

interface PromptSource {
  id: number;
  document_id: string;
  chunk_id: string;
  text?: string;
  source_url?: string;
  messages?: { szerep: 'panaszos' | 'cég'; szöveg: string }[];
}

interface ModelCall {
  model: string;
  messages: { role: string; content: string }[];
  response?: string;
  options: { num_ctx: number; num_predict: number; temperature: number };
  metrics: {
    model: string;
    estimated_input_tokens: number;
    prompt_eval_count: number | null;
    eval_count: number | null;
    total_duration_ns: number | null;
    load_duration_ns: number | null;
    tokenizer_model?: string;
    tokenizer_revision?: string;
    input_budget_tokens?: number;
    safety_tokens?: number;
    prompt_token_delta?: number | null;
  };
}

interface TurnDetails {
  run_id: string;
  started_at: string;
  completed_at: string;
  rewritten_question: string | null;
  chunk_config_id: string;
  collection_name: string;
  embedding_model: string;
  max_distance: number;
  direct_hits: SearchHit[];
  rewritten_hits: SearchHit[];
  context_excluded_chunk_ids?: string[];
  context_excluded_document_ids?: string[];
  retrieval_top_k?: number;
  chunk_tokenizer_model?: string;
  chunk_tokenizer_revision?: string;
  sources_in_prompt: PromptSource[];
  model_calls: Partial<Record<'rewrite' | 'answer' | 'retry', ModelCall>>;
  marked_source?: { document_id: string; url: string } | null;
  elapsed_ms: number;
  retried_answer: boolean;
  used_answer_fallback: boolean;
}

interface DetailsState {
  question: string;
  data?: TurnDetails;
  loading?: boolean;
  message?: string;
  auditUrl?: string;
}

@Component({
  selector: 'app-chat-turn-details',
  imports: [DatePipe, DecimalPipe],
  templateUrl: './turn-details.html',
  styleUrl: './turn-details.scss',
})
export class ChatTurnDetails {
  private readonly http = inject(HttpClient);
  private readonly dialog = viewChild.required<ElementRef<HTMLDialogElement>>('dialog');

  readonly state = signal<DetailsState | null>(null);
  readonly exporting = signal(false);
  readonly exportError = signal('');
  readonly stages = [
    { key: 'rewrite', label: 'Kérdés átfogalmazása' },
    { key: 'answer', label: 'Válasz generálása' },
    { key: 'retry', label: 'Újrapróbálás' },
  ] as const;
  readonly outcomes: Record<string, string> = {
    selected: 'Jelölt',
    duplicate: 'Ismétlődő találat',
    out_of_range: 'Távolsághatáron túl',
    no_company_answer: 'Nincs céges válasz',
    outside_top: 'Jelöltlimiten túl',
  };

  async open(question: string, url: string | null): Promise<void> {
    this.exporting.set(false);
    this.exportError.set('');
    const pending: DetailsState = url
      ? { question, loading: true }
      : {
          question,
          message: 'Ehhez a korábbi válaszhoz még nem készült mentett részletezés.',
        };
    this.state.set(pending);
    this.dialog().nativeElement.showModal();
    if (!url) {
      return;
    }

    try {
      const data = await firstValueFrom(this.http.get<TurnDetails>(url));
      if (this.state() === pending) {
        this.state.set({ question, data, auditUrl: url.replace(/\/details$/, '/audit') });
      }
    } catch {
      if (this.state() === pending) {
        this.state.set({ question, message: 'A válasz részletei nem tölthetők be.' });
      }
    }
  }

  async downloadAudit(): Promise<void> {
    const current = this.state();
    if (!current?.data || !current.auditUrl || this.exporting()) return;
    this.exporting.set(true);
    this.exportError.set('');
    try {
      const blob = await firstValueFrom(this.http.get(current.auditUrl, { responseType: 'blob' }));
      if (this.state() !== current) return;
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `rag-audit-${current.data.run_id}.json`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch {
      if (this.state() === current)
        this.exportError.set('Az auditexport nem tölthető le. Próbáld újra.');
    } finally {
      if (this.state() === current) this.exporting.set(false);
    }
  }
}
