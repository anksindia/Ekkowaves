import { DownloadIcon } from 'lucide-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';
import { getBridge } from './bridge';
import { Button } from './ui/button';
import { errorFromResponse } from '@/lib/api/client';
import { saveExport } from '@/lib/export-history';

/** Browser (no Electron bridge) fallback: fetch, then hand the blob to the download bar. */
async function browserDownload(url: string, suggestedName: string) {
  const response = await fetch(url);
  if (!response.ok) throw await errorFromResponse(response);
  const objectUrl = URL.createObjectURL(await response.blob());
  const anchor = document.createElement('a');
  anchor.href = objectUrl;
  anchor.download = suggestedName;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(objectUrl), 30_000);
}

export function SaveAudioButton({
  url,
  mp3Url,
  suggestedName,
  disabled = false,
}: {
  url?: string;
  /** When set, a second button saves the same take as MP3. */
  mp3Url?: string;
  /** WAV file name; the MP3 button swaps the extension. */
  suggestedName: string;
  disabled?: boolean;
}) {
  const { t } = useTranslation();
  const [saving, setSaving] = useState(false);
  const bridge = getBridge();

  const save = async (target: string, name: string) => {
    setSaving(true);
    try {
      if (!bridge) {
        await browserDownload(target, name);
        return;
      }
      const saved = await saveExport(target, name);
      if (!saved) return;
      if (!saved.canceled && saved.path) {
        const path = saved.path;
        toast.success(t('clone.saved_to', { path }), {
          action: {
            label: t('clone.reveal'),
            onClick: () =>
              void bridge.files.revealPath(path).catch((error) => {
                const message = error instanceof Error ? error.message : String(error);
                toast.error(t('clone.download_failed', { message }));
              }),
          },
        });
      }
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      toast.error(t('clone.download_failed', { message }));
    } finally {
      setSaving(false);
    }
  };

  const busy = disabled || saving;
  return (
    <>
      <Button
        variant="ghost"
        size="sm"
        onClick={() => url && void save(url, suggestedName)}
        disabled={busy || !url}
      >
        <DownloadIcon />
        {t('clone.download')}
      </Button>
      {mp3Url && (
        <Button
          variant="ghost"
          size="sm"
          onClick={() => void save(mp3Url, suggestedName.replace(/\.wav$/i, '') + '.mp3')}
          disabled={busy}
        >
          <DownloadIcon />
          {t('clone.download_mp3')}
        </Button>
      )}
    </>
  );
}
