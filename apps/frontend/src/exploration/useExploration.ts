import { useEffect, useMemo, useSyncExternalStore } from 'react';
import { createAnalysisClient } from './api.ts';
import { createExplorationStore } from './state.ts';

type Options = { client?: Parameters<typeof createExplorationStore>[0]; initialText?: string; debounceMs?: number };

const defaultClient = createAnalysisClient();

export function useExploration({ client = defaultClient, initialText = '', debounceMs = 200 }: Options = {}) {
  // initialText seeds the store; apply later text edits/presets through actions.setText.
  const store = useMemo(() => createExplorationStore(client, { initialText, debounceMs }), [client, initialText, debounceMs]);
  useEffect(() => () => store.cancelPending(), [store]);
  const state = useSyncExternalStore(store.subscribe, store.getSnapshot, store.getSnapshot);
  return { state, actions: store };
}
