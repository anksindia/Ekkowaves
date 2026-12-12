import { Link } from '@tanstack/react-router';
import { useTranslation } from 'react-i18next';
import { PanelLeftIcon, PanelLeftOpenIcon, SettingsIcon } from 'lucide-react';
import type { KeyboardEvent } from 'react';
import { brandIcon } from '@/lib/brand';
import { appVersion, isMac } from '@/components/bridge';
import { cn } from '@/lib/utils';
import { Button, buttonVariants } from '@/components/ui/button';
import { usePaneResize } from '@/hooks/use-pane-resize';
import { setWorkspace, useWorkspace, type SidebarSection } from '@/lib/store/workspace';
import { useWorkspaceSidebarState } from './use-workspace-sidebar';
import { VoicesSidebar } from '@/features/clone/voices-sidebar';
import { WorkspaceNavigation } from './workspace-menu';
import { StatusBar } from './status-bar';

export function versionTranslationKey(development: boolean) {
  return development ? ('app.version_dev' as const) : ('app.version' as const);
}

const SIDEBAR_SECTIONS = [
  ['menu', 'sidebarTabs.menu'],
  ['voices', 'sidebarTabs.voices'],
  ['system', 'sidebarTabs.system'],
] as const;
const sidebarTabId = (section: SidebarSection) => `sidebar-tab-${section}`;
const sidebarPanelId = (section: SidebarSection) => `sidebar-panel-${section}`;

function SidebarTabs({ section }: { section: SidebarSection }) {
  const { t } = useTranslation();
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const step = event.key === 'ArrowRight' ? 1 : event.key === 'ArrowLeft' ? -1 : 0;
    if (!step) return;
    event.preventDefault();
    const index = SIDEBAR_SECTIONS.findIndex(([id]) => id === section);
    const next = SIDEBAR_SECTIONS[(index + step + SIDEBAR_SECTIONS.length) % SIDEBAR_SECTIONS.length][0];
    setWorkspace({ sidebarSection: next });
    document.getElementById(sidebarTabId(next))?.focus();
  };
  return (
    <div
      role="tablist"
      aria-label={t('nav.workspaces')}
      onKeyDown={onKeyDown}
      className="mx-3 mb-2 grid shrink-0 grid-cols-3 gap-1 rounded-lg bg-[var(--sidebar-control-surface)] p-1"
    >
      {SIDEBAR_SECTIONS.map(([id, label]) => {
        const selected = id === section;
        return (
          <button
            key={id}
            id={sidebarTabId(id)}
            type="button"
            role="tab"
            aria-selected={selected}
            aria-controls={sidebarPanelId(id)}
            tabIndex={selected ? 0 : -1}
            title={t(label)}
            onClick={() => setWorkspace({ sidebarSection: id })}
            className={cn(
              'flex h-8 min-w-0 items-center justify-center rounded-md px-1.5 text-[0.8125rem] font-medium text-sidebar-muted-foreground outline-none transition-colors hover:text-sidebar-foreground focus-visible:ring-2 focus-visible:ring-ring',
              selected && 'bg-[var(--sidebar-row-active)] text-sidebar-foreground shadow-xs',
            )}
          >
            <span className="truncate">{t(label)}</span>
          </button>
        );
      })}
    </div>
  );
}

export function WorkspaceSidebar() {
  const { t } = useTranslation();
  const mac = isMac();
  const versionLabel = t(versionTranslationKey(import.meta.env.DEV), {
    version: appVersion(),
  });
  const { libraryOpen, libraryTab, sidebarSection } = useWorkspace();
  // One source of truth for "rail or full sidebar": the header toggle and the
  // sidebar's own buttons used to keep separate copies of this state.
  const { compact, compactViewport, forceExpanded, secondaryWorkspace, setOpen } =
    useWorkspaceSidebarState();
  const sidebarResize = usePaneResize({
    storageKey: 'EkkoWaves.library-width',
    side: 'left',
    minimum: mac ? 288 : 220,
    initial: mac ? 288 : 256,
    maximum: 360,
    reserve: compactViewport && secondaryWorkspace && forceExpanded ? 520 : 640,
    enabled: libraryOpen,
  });
  return (
    <>
      {compact && (
        <aside
          aria-label={t('clone.saved_profiles')}
          data-slot="compact-main-sidebar"
          onDoubleClick={() => setOpen(true)}
          className={cn(
            'brand-sidebar relative isolate grid h-dvh min-h-0 shrink-0 grid-rows-[auto_minmax(0,1fr)_auto_auto] overflow-hidden bg-sidebar',
            mac ? 'w-16' : 'w-12 border-r border-border/50',
          )}
        >
          {mac && (
            <span
              aria-hidden="true"
              data-slot="compact-sidebar-divider"
              className="pointer-events-none absolute top-[72px] right-0 bottom-0 w-px bg-border/50"
            />
          )}
          <div
            className={cn(
              'workspace-titlebar flex shrink-0 justify-center',
              mac ? 'min-h-[72px] items-end pb-1' : 'h-12 items-center',
            )}
          >
            {/* The rail can always reopen itself, on every platform: the
                brand icon alone gave Windows/Linux no local control. */}
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label={t('clone.toggle_sidebar')}
              aria-expanded={false}
              onClick={() => setOpen(true)}
              className="shrink-0 outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              {mac ? (
                <PanelLeftOpenIcon className="size-5" aria-hidden="true" />
              ) : (
                <img src={brandIcon} alt="" className="size-6 shrink-0 rounded-md object-contain" />
              )}
            </Button>
          </div>
          <WorkspaceNavigation compact />
          {!mac && <StatusBar compact />}
          <div
            className={cn(
              'shrink-0 border-t border-border/50 py-2',
              mac ? 'grid grid-cols-2 items-center gap-1 px-1' : 'flex flex-col items-center gap-1',
            )}
          >
            <Link
              to="/settings"
              aria-label={t('nav.settings')}
              title={t('nav.settings')}
              className={cn(
                buttonVariants({
                  variant: 'ghost',
                  size: mac ? 'icon-xs' : 'icon-sm',
                }),
                'workspace-nav-item',
              )}
            >
              <SettingsIcon
                className="workspace-nav-icon"
                data-tone="settings"
              />
            </Link>
            {mac && <StatusBar compact inline />}
          </div>
        </aside>
      )}
      {libraryOpen && !compact && (
        <aside
          ref={sidebarResize.host}
          style={{ width: sidebarResize.width }}
          aria-label={t('clone.saved_profiles')}
          className="brand-sidebar relative isolate grid h-full min-h-0 min-w-0 shrink-0 grid-cols-[minmax(0,1fr)] grid-rows-[auto_auto_minmax(0,1fr)_auto] overflow-hidden border-r border-border/50 bg-sidebar"
        >
          <header
            className={cn(
              'workspace-titlebar flex shrink-0 items-center gap-2 px-4',
              mac && 'pl-24',
            )}
          >
            <Link
              to="/"
              aria-label={`${t('app.name')} ${versionLabel}`}
              className="flex min-w-0 flex-1 items-center gap-2.5 rounded outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <img src={brandIcon} alt="" className="size-7 shrink-0 rounded-md object-contain" />
              <span className="flex min-w-0 flex-col leading-tight">
                <span className="truncate text-base font-semibold tracking-tight">{t('app.name')}</span>
                <span className="text-[11px] leading-none text-muted-foreground tabular-nums">
                  {versionLabel}
                </span>
              </span>
            </Link>
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label={t('common.close')}
              onClick={() => setOpen(false)}
            >
              <PanelLeftIcon />
            </Button>
          </header>
          <div
            {...sidebarResize.separatorProps}
            aria-label={t('clone.saved_profiles')}
            className="absolute inset-y-0 right-0 z-20 w-2 cursor-col-resize touch-none outline-none hover:bg-primary/15 focus-visible:bg-primary/30"
          />
          {/* Navigation, the voice library and system status each get the full
              height of their own tab instead of sharing three cramped scroll areas. */}
          <SidebarTabs section={sidebarSection} />
          <div className="relative min-h-0 min-w-0">
            <div
              id={sidebarPanelId('menu')}
              role="tabpanel"
              aria-labelledby={sidebarTabId('menu')}
              hidden={sidebarSection !== 'menu'}
              className="absolute inset-0 overflow-y-auto overscroll-contain"
            >
              <WorkspaceNavigation />
            </div>
            <div
              id={sidebarPanelId('voices')}
              role="tabpanel"
              aria-labelledby={sidebarTabId('voices')}
              hidden={sidebarSection !== 'voices'}
              className="absolute inset-0 flex min-h-0 flex-col"
            >
              <VoicesSidebar key={libraryTab} initialTab={libraryTab} />
            </div>
            <div
              id={sidebarPanelId('system')}
              role="tabpanel"
              aria-labelledby={sidebarTabId('system')}
              hidden={sidebarSection !== 'system'}
              className="absolute inset-0 overflow-y-auto overscroll-contain"
            >
              <StatusBar fill />
            </div>
          </div>
          <div className="flex min-w-0 shrink-0 items-center border-t border-border/50 px-3 py-2">
            <Link
              to="/settings"
              className={cn(buttonVariants({ variant: 'ghost', size: 'sm' }), 'workspace-nav-item')}
            >
              <SettingsIcon className="workspace-nav-icon" data-tone="settings" />
              {t('nav.settings')}
            </Link>
          </div>
        </aside>
      )}
    </>
  );
}
