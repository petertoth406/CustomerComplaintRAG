import { DecimalPipe, NgTemplateOutlet, PercentPipe } from '@angular/common';
import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import {
  Component,
  computed,
  DestroyRef,
  HostListener,
  inject,
  OnInit,
  signal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { firstValueFrom, timeout } from 'rxjs';

import {
  ChunkConfiguration,
  ConfigurationSummary,
  DocumentState,
  SearchResponse,
  SearchResult,
  SearchRun,
  SearchTestCase,
  SearchTestSet,
  SourceConversation,
} from './search-tests.models';

@Component({
  selector: 'app-search-tests',
  imports: [DecimalPipe, PercentPipe, NgTemplateOutlet, FormsModule],
  templateUrl: './search-tests.html',
  styleUrl: './search-tests.scss',
})
export class SearchTests implements OnInit {
  private readonly http = inject(HttpClient);
  private readonly destroyRef = inject(DestroyRef);
  private destroyed = false;
  private stopRequested = false;

  readonly selectedTopK = signal(3);
  readonly validTopK = computed(
    () =>
      Number.isInteger(this.selectedTopK()) &&
      this.selectedTopK() >= 1 &&
      this.selectedTopK() <= 20,
  );
  readonly evaluatedTopK = computed(() => this.run()?.evaluated_top_k ?? this.selectedTopK());
  readonly testSet = signal<SearchTestSet | null>(null);
  readonly configurations = signal<ChunkConfiguration[]>([]);
  readonly loading = signal(false);
  readonly error = signal('');
  readonly run = signal<SearchRun | null>(null);
  readonly activeRequest = signal('');
  readonly expandedCase = signal<string | null>(null);
  readonly documents = signal<Record<string, DocumentState>>({});
  readonly stopping = signal(false);
  readonly busy = computed(() => this.run()?.status === 'running');
  readonly total = computed(() => {
    const run = this.run();
    return run
      ? run.test_set.cases.length * run.configurations.length
      : (this.testSet()?.cases.length ?? 0) * this.configurations().length;
  });
  readonly completed = computed(() => this.run()?.results.length ?? 0);
  readonly summaries = computed(() => this.summarize(this.run()));
  readonly resultLookup = computed(() => {
    const results = new Map<string, SearchResult>();
    for (const result of this.run()?.results ?? []) {
      results.set(`${result.case_id}:${result.chunk_config_id}`, result);
    }
    return results;
  });

  constructor() {
    this.destroyRef.onDestroy(() => {
      this.destroyed = true;
    });
  }

  ngOnInit(): void {
    void this.load();
  }

  @HostListener('window:beforeunload', ['$event'])
  beforeUnload(event: BeforeUnloadEvent): void {
    if (this.busy()) {
      event.preventDefault();
    }
  }

  canLeave(): boolean {
    return (
      !this.busy() ||
      window.confirm('A tesztfutás még tart. Elhagyod az oldalt és megszakítod a futást?')
    );
  }

  async load(): Promise<void> {
    if (this.busy() || this.loading()) return;
    this.loading.set(true);
    this.error.set('');
    try {
      const [testSet, options] = await Promise.all([
        firstValueFrom(
          this.http
            .get<SearchTestSet>('/api/v1/search-tests/cases')
            .pipe(timeout(30000), takeUntilDestroyed(this.destroyRef)),
        ),
        firstValueFrom(
          this.http
            .get<{ configurations: ChunkConfiguration[] }>('/api/v1/chat/configurations')
            .pipe(timeout(30000), takeUntilDestroyed(this.destroyRef)),
        ),
      ]);
      if (!options.configurations.length)
        throw new Error('Nincs elérhető chunkolási konfiguráció.');
      this.run.set(null);
      this.expandedCase.set(null);
      this.documents.set({});
      this.testSet.set(testSet);
      this.configurations.set(options.configurations);
    } catch (error) {
      if (!this.destroyed) this.error.set(this.errorMessage(error));
    } finally {
      this.loading.set(false);
    }
  }

  async start(): Promise<void> {
    const testSet = this.testSet();
    if (!testSet || !this.configurations().length || this.busy() || !this.validTopK()) return;
    this.stopRequested = false;
    this.stopping.set(false);
    this.run.set({
      schema_version: 2,
      started_at: new Date().toISOString(),
      finished_at: null,
      status: 'running',
      evaluated_top_k: this.selectedTopK(),
      metric_scope: `A cases.json megadott forrásazonosítóinak megtalálása az első ${this.selectedTopK()} chunk között. Más releváns források nincsenek automatikusan megítélve. A hibás keresések nem szerepelnek a Hit@${this.selectedTopK()} és MRR@${this.selectedTopK()} nevezőjében.`,
      test_set: structuredClone(testSet),
      configurations: structuredClone(this.configurations()),
      results: [],
    });
    const snapshot = this.run()!;
    for (const testCase of snapshot.test_set.cases) {
      for (const config of snapshot.configurations) {
        if (this.stopRequested || this.destroyed) break;
        this.activeRequest.set(`${testCase.id} / ${this.configurationLabel(config)}`);
        const request = {
          query: testCase.question,
          chunk_config_id: config.id,
          top_k: snapshot.evaluated_top_k,
        };
        const startedAt = new Date().toISOString();
        let response: SearchResponse | null = null;
        let errorMessage: string | null = null;
        try {
          response = await firstValueFrom(
            this.http
              .post<SearchResponse>('/api/v1/search', request)
              .pipe(timeout(120000), takeUntilDestroyed(this.destroyRef)),
          );
        } catch (error) {
          if (this.destroyed) return;
          errorMessage = this.errorMessage(error);
        }
        if (this.destroyed) return;
        const sourceIds = new Set(testCase.source_documents.map((source) => source.document_id));
        const firstHit = response?.results
          .slice(0, snapshot.evaluated_top_k)
          .find((hit) => sourceIds.has(hit.document_id));
        const result: SearchResult = {
          case_id: testCase.id,
          chunk_config_id: config.id,
          started_at: startedAt,
          status: errorMessage === null ? 'ok' : 'error',
          request,
          response,
          first_source_rank: firstHit?.rank ?? null,
          error: errorMessage,
        };
        this.run.update((run) => (run ? { ...run, results: [...run.results, result] } : run));
      }
      if (this.stopRequested || this.destroyed) break;
    }
    this.run.update((run) =>
      run
        ? {
            ...run,
            status: run.results.length === this.total() ? 'completed' : 'stopped',
            finished_at: new Date().toISOString(),
          }
        : run,
    );
    this.activeRequest.set('');
    this.stopping.set(false);
  }

  stop(): void {
    this.stopRequested = true;
    this.stopping.set(true);
  }

  result(caseId: string, configId: string): SearchResult | undefined {
    return this.resultLookup().get(`${caseId}:${configId}`);
  }

  isSource(testCase: SearchTestCase, documentId: string): boolean {
    return testCase.source_documents.some((source) => source.document_id === documentId);
  }

  configurationLabel(config: ChunkConfiguration): string {
    return config.strategy === 'structural'
      ? 'Strukturális'
      : `${config.max_tokens} / ${config.overlap_tokens} token`;
  }

  toggleCase(caseId: string): void {
    this.expandedCase.update((value) => (value === caseId ? null : caseId));
  }

  async openDocument(event: Event, documentId: string): Promise<void> {
    if (!(event.target as HTMLDetailsElement).open) return;
    await this.loadDocument(documentId);
  }

  private async loadDocument(documentId: string): Promise<void> {
    if (this.documents()[documentId]) return;
    this.documents.update((documents) => ({ ...documents, [documentId]: { loading: true } }));
    try {
      const document = await firstValueFrom(
        this.http
          .get<SourceConversation>(
            `/api/v1/search-tests/documents/${encodeURIComponent(documentId)}`,
          )
          .pipe(timeout(30000), takeUntilDestroyed(this.destroyRef)),
      );
      this.documents.update((documents) => ({
        ...documents,
        [documentId]: { loading: false, document },
      }));
    } catch (error) {
      if (!this.destroyed)
        this.documents.update((documents) => ({
          ...documents,
          [documentId]: { loading: false, error: this.errorMessage(error) },
        }));
    }
  }

  retryDocument(documentId: string): void {
    this.documents.update((documents) => {
      const updated = { ...documents };
      delete updated[documentId];
      return updated;
    });
    void this.loadDocument(documentId);
  }

  download(): void {
    const run = this.run();
    if (!run || this.busy()) return;
    const json = JSON.stringify({ ...run, summary: this.summaries() }, null, 2);
    const url = URL.createObjectURL(new Blob([json], { type: 'application/json;charset=utf-8' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = 'search_result.json';
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  private summarize(run: SearchRun | null): ConfigurationSummary[] {
    if (!run) return [];
    return run.configurations.map((config) => {
      const results = run.results.filter((result) => result.chunk_config_id === config.id);
      const successful = results.filter((result) => result.status === 'ok');
      const hits = successful.filter((result) => result.first_source_rank !== null);
      return {
        chunk_config_id: config.id,
        completed: results.length,
        successful: successful.length,
        errors: results.length - successful.length,
        source_hits: hits.length,
        hit_at_k: successful.length ? hits.length / successful.length : null,
        mrr_at_k: successful.length
          ? hits.reduce((sum, result) => sum + 1 / result.first_source_rank!, 0) / successful.length
          : null,
      };
    });
  }

  private errorMessage(error: unknown): string {
    if (error instanceof HttpErrorResponse) {
      const detail = error.error?.detail;
      return typeof detail === 'string'
        ? detail
        : error.status === 0
          ? 'Az API nem érhető el.'
          : `API-hiba (${error.status}).`;
    }
    return error instanceof Error ? error.message : 'Ismeretlen hiba.';
  }
}
