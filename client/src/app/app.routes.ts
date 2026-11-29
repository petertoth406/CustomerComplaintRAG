import { Routes } from '@angular/router';

export const routes: Routes = [
  {
    path: '',
    pathMatch: 'full',
    loadComponent: () => import('./chat/chat').then((module) => module.Chat),
  },
  { path: 'chat', pathMatch: 'full', redirectTo: '' },
  {
    path: 'search-tests',
    loadComponent: () => import('./search-tests/search-tests').then((module) => module.SearchTests),
    canDeactivate: [(component: { canLeave(): boolean }) => component.canLeave()],
  },
  {
    path: 'api-console',
    loadComponent: () => import('./api-console/api-console').then((module) => module.ApiConsole),
  },
  {
    path: 'statistics',
    loadComponent: () =>
      import('./statistics/statistics-shell').then((module) => module.StatisticsShell),
    children: [
      { path: '', pathMatch: 'full', redirectTo: 'overview' },
      {
        path: 'overview',
        loadComponent: () =>
          import('./statistics/statistics-overview').then((module) => module.StatisticsOverview),
      },
      {
        path: 'processing',
        loadComponent: () =>
          import('./statistics/statistics-processing').then(
            (module) => module.StatisticsProcessing,
          ),
      },
      {
        path: 'pages',
        loadComponent: () =>
          import('./statistics/statistics-pages').then((module) => module.StatisticsPages),
      },
      {
        path: 'chunks',
        loadComponent: () =>
          import('./statistics/statistics-chunks').then((module) => module.StatisticsChunks),
      },
    ],
  },
  { path: '**', redirectTo: '' },
];
