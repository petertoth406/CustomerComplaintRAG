import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import {
  afterNextRender,
  Component,
  ElementRef,
  inject,
  Injector,
  OnInit,
  signal,
  viewChild,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';

import { ChatTurnDetails } from './turn-details';

interface Turn {
  number: number;
  question: string;
  answer: string;
  has_details: boolean;
}

interface ConversationSummary {
  id: string;
  title: string | null;
}

interface Conversation extends ConversationSummary {
  turns: Turn[];
}

interface ChunkConfiguration {
  id: string;
  strategy: 'structural' | 'fixed_token';
  max_tokens: number | null;
  overlap_tokens: number;
}

interface ChatConfigurations {
  default_chunk_config_id: string;
  configurations: ChunkConfiguration[];
}

const CONVERSATIONS_URL = '/api/v1/chat/conversations';

@Component({
  selector: 'app-chat',
  imports: [FormsModule, RouterLink, ChatTurnDetails],
  templateUrl: './chat.html',
  styleUrl: './chat.scss',
})
export class Chat implements OnInit {
  private readonly http = inject(HttpClient);
  private readonly injector = inject(Injector);
  private readonly transcript = viewChild<ElementRef<HTMLElement>>('transcript');
  private readonly titleInput = viewChild<ElementRef<HTMLInputElement>>('titleInput');
  private readonly turnDetails = viewChild.required(ChatTurnDetails);

  readonly conversations = signal<ConversationSummary[]>([]);
  readonly active = signal<Conversation | null>(null);
  readonly busy = signal(false);
  readonly pendingQuestion = signal('');
  readonly error = signal('');
  readonly editingId = signal<string | null>(null);
  readonly maxTitleLength = 80;
  readonly maxQuestionLength = 8000;
  readonly chunkConfigurations = signal<ChunkConfiguration[]>([]);
  chunkConfigId = '';
  draft = '';
  renameDraft = '';

  ngOnInit(): void {
    void this.loadHistory();
  }

  async loadHistory(): Promise<void> {
    await this.run(async () => {
      const options = await firstValueFrom(
        this.http.get<ChatConfigurations>('/api/v1/chat/configurations'),
      );
      this.chunkConfigurations.set(options.configurations);
      if (!options.configurations.some((config) => config.id === this.chunkConfigId)) {
        this.chunkConfigId = options.default_chunk_config_id;
      }
      await this.openLatestConversation();
    });
  }

  configurationLabel(config: ChunkConfiguration): string {
    return config.strategy === 'structural'
      ? 'Dokumentumszerkezet alapján'
      : `${config.max_tokens} token / ${config.overlap_tokens} token átfedés`;
  }

  async openConversation(id: string): Promise<void> {
    await this.run(async () => {
      this.show(await this.readConversation(id));
      this.draft = '';
      this.cancelRename();
    });
  }

  async newConversation(): Promise<void> {
    await this.run(async () => {
      await this.createConversation();
      this.draft = '';
      this.cancelRename();
    });
  }

  startRename(conversation: ConversationSummary): void {
    this.renameDraft = conversation.title ?? '';
    this.editingId.set(conversation.id);
    afterNextRender(
      () => {
        const input = this.titleInput()?.nativeElement;
        input?.focus();
        input?.select();
      },
      { injector: this.injector },
    );
  }

  cancelRename(): void {
    this.editingId.set(null);
  }

  async renameConversation(id: string): Promise<void> {
    const title = this.renameDraft.trim();
    if (!title || title.length > this.maxTitleLength) {
      return;
    }

    await this.run(async () => {
      const updated = await firstValueFrom(
        this.http.patch<ConversationSummary>(`${CONVERSATIONS_URL}/${id}`, { title }),
      );
      this.conversations.update((items) => items.map((item) => (item.id === id ? updated : item)));
      this.active.update((active) =>
        active?.id === id ? { ...active, title: updated.title } : active,
      );
      this.cancelRename();
    });
  }

  async deleteConversation(conversation: ConversationSummary): Promise<void> {
    const title = conversation.title ?? 'Új beszélgetés';
    if (!window.confirm(`Törlöd ezt a beszélgetést az üzeneteivel együtt?\n\n${title}`)) {
      return;
    }

    await this.run(async () => {
      await firstValueFrom(this.http.delete<void>(`${CONVERSATIONS_URL}/${conversation.id}`));
      this.conversations.update((items) => items.filter((item) => item.id !== conversation.id));
      this.cancelRename();
      if (this.active()?.id === conversation.id || this.conversations().length === 0) {
        this.active.set(null);
        this.draft = '';
        await this.openLatestConversation();
      }
    });
  }

  openTurnDetails(conversation: Conversation, turn: Turn): void {
    const url = turn.has_details
      ? `${CONVERSATIONS_URL}/${conversation.id}/turns/${turn.number}/details`
      : null;
    void this.turnDetails().open(turn.question, url);
  }

  async send(): Promise<void> {
    const conversation = this.active();
    const question = this.draft.trim();
    if (!conversation || !question || question.length > this.maxQuestionLength || !this.chunkConfigId) {
      return;
    }

    await this.run(async () => {
      this.pendingQuestion.set(question);
      this.scrollToLatest();
      try {
        const updated = await firstValueFrom(
          this.http.post<Conversation>(`${CONVERSATIONS_URL}/${conversation.id}/turns`, {
            question,
            after: conversation.turns.length,
            chunk_config_id: this.chunkConfigId,
          }),
        );
        this.show(updated, true);
        this.draft = '';
      } catch (error) {
        if (error instanceof HttpErrorResponse && error.status === 409) {
          this.show(await this.readConversation(conversation.id), true);
        } else if (error instanceof HttpErrorResponse && error.status === 404) {
          this.active.set(null);
          await this.openLatestConversation();
        }
        throw error;
      } finally {
        this.pendingQuestion.set('');
      }
    });
  }

  private async openLatestConversation(): Promise<void> {
    const conversations = await firstValueFrom(
      this.http.get<ConversationSummary[]>(CONVERSATIONS_URL),
    );
    this.conversations.set(conversations);
    const latest = conversations[0];
    if (latest) {
      this.show(await this.readConversation(latest.id));
    } else {
      await this.createConversation();
    }
  }

  private async createConversation(): Promise<void> {
    const conversation = await firstValueFrom(
      this.http.post<Conversation>(CONVERSATIONS_URL, null),
    );
    this.show(conversation, true);
  }

  private readConversation(id: string): Promise<Conversation> {
    return firstValueFrom(this.http.get<Conversation>(`${CONVERSATIONS_URL}/${id}`));
  }

  private show(conversation: Conversation, moveToTop = false): void {
    this.active.set(conversation);
    if (moveToTop) {
      const { id, title } = conversation;
      this.conversations.update((items) => [
        { id, title },
        ...items.filter((item) => item.id !== id),
      ]);
    }
    this.scrollToLatest();
  }

  private scrollToLatest(): void {
    afterNextRender(
      () => {
        const element = this.transcript()?.nativeElement;
        element?.scrollTo(0, element.scrollHeight);
      },
      { injector: this.injector },
    );
  }

  private async run(action: () => Promise<void>): Promise<void> {
    if (this.busy()) {
      return;
    }
    this.busy.set(true);
    this.error.set('');
    try {
      await action();
    } catch (error) {
      const detail: unknown = error instanceof HttpErrorResponse ? error.error?.detail : undefined;
      this.error.set(typeof detail === 'string' ? detail : 'A chatkérés sikertelen. Próbáld újra.');
    } finally {
      this.busy.set(false);
    }
  }
}
