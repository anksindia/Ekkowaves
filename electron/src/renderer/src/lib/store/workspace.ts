import { useSyncExternalStore } from 'react';
export type SidebarSection = 'menu' | 'voices' | 'system';
const SECTIONS: readonly SidebarSection[] = ['menu', 'voices', 'system'];
type Layout = {
  expandedLibraryContext?: string | null;
  editingProfileId?: string | null;
  panel: 'voice' | null;
  libraryOpen: boolean;
  libraryTab: 'voices' | 'takes';
  /** Which of the main sidebar's three tabs is showing. */
  sidebarSection: SidebarSection;
  /** Shrink the sidebar to a rail when a workspace opens its own side panel on a narrow window. */
  autoCollapseSidebar: boolean;
};
const key = 'EkkoWaves.workspace-layout';
const defaults: Layout = {
  panel: null,
  libraryOpen: true,
  libraryTab: 'voices',
  sidebarSection: 'menu',
  autoCollapseSidebar: true,
};
function read(): Layout {
  try {
    const value = JSON.parse(localStorage.getItem(key) ?? '{}');
    return {
      // Voice controls moved to a composer popover; a stored 'settings' pane is dropped.
      panel: value?.panel === 'voice' ? 'voice' : null,
      libraryOpen: typeof value?.libraryOpen === 'boolean' ? value.libraryOpen : true,
      libraryTab: value?.libraryTab === 'takes' ? 'takes' : 'voices',
      sidebarSection: SECTIONS.includes(value?.sidebarSection) ? value.sidebarSection : 'menu',
      autoCollapseSidebar:
        typeof value?.autoCollapseSidebar === 'boolean' ? value.autoCollapseSidebar : true,
    };
  } catch {
    return defaults;
  }
}
let current = read();
const listeners = new Set<() => void>();
export function setWorkspace(patch: Partial<Layout>) {
  current = { ...current, ...patch };
  try {
    localStorage.setItem(key, JSON.stringify(current));
  } catch {
    /* Session layout remains available. */
  }
  listeners.forEach((listener) => listener());
}
export function useWorkspace() {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    () => current,
  );
}
