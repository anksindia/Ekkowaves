import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { apiJson } from '@/lib/api/client';
import { instructToVdStates } from '@shared/utils/voiceInstruct';

interface Personality {
  id: string;
  name: string;
  instruct: string;
  is_demo?: boolean;
}

/** Text-only preset chips: the label says what the preset is; icons only
 *  guessed at it. Shared with the design page's other starting points. */
export const presetChipClass =
  'rounded-full px-3 font-normal aria-pressed:border-primary/50 aria-pressed:bg-primary/12 aria-pressed:text-foreground';

function sameRecipe(current: Record<string, string>, recipe: Record<string, string>): boolean {
  return Object.entries(recipe).every(([category, value]) => current[category] === value);
}

export function PersonalityPresets({
  disabled,
  attrs = {},
  onSelect,
}: {
  disabled: boolean;
  attrs?: Record<string, string>;
  onSelect: (attrs: Record<string, string>) => void;
}) {
  const { t } = useTranslation();
  const query = useQuery({
    queryKey: ['personalities'],
    queryFn: ({ signal }) => apiJson<Personality[]>('/personalities', { signal }),
    staleTime: Infinity,
  });
  return (
    <div className="flex flex-wrap gap-1.5">
      {query.data
        ?.filter((personality) => !personality.is_demo)
        .map((personality) => {
          const recipe = instructToVdStates(personality.instruct);
          const active = sameRecipe(attrs, recipe);
          return (
            <Button
              key={personality.id}
              type="button"
              size="sm"
              variant="outline"
              className={presetChipClass}
              aria-pressed={active}
              disabled={disabled}
              onClick={() => onSelect(active ? instructToVdStates('') : recipe)}
            >
              {t('clone.personality_' + personality.id, {
                defaultValue: personality.name,
              })}
            </Button>
          );
        })}
      {query.isError && (
        <Button
          type="button"
          variant="ghost"
          size="xs"
          disabled={disabled}
          onClick={() => void query.refetch()}
        >
          {t('backend.retry')}
        </Button>
      )}
    </div>
  );
}
