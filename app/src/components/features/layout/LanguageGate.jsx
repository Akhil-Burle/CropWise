import { ChevronRight } from 'lucide-react';
import { LANGUAGE_OPTIONS } from '@/i18n';
import { usePrefs } from '@/store/prefsStore';
import Logo from '../brand/Logo';

/**
 * First launch: pick a language before anything else. Each option is written in its own
 * script, with the English name small underneath, so nobody needs to read English first.
 */
export default function LanguageGate({ children }) {
  const chosen = usePrefs((s) => s.langChosen);
  const chooseLang = usePrefs((s) => s.chooseLang);
  if (chosen) return children;
  return (
    <main className="flex min-h-screen items-start bg-bg paper-grain px-4 py-10 sm:items-center">
      <div className="mx-auto w-full max-w-md">
        <div className="mb-8">
          <Logo />
        </div>
        <h1 className="mb-1 text-[1.75rem] font-semibold leading-tight" lang="en">Choose your language</h1>
        <p className="mb-6 text-lg text-ink-muted" lang="hi">अपनी भाषा चुनें · ನಿಮ್ಮ ಭಾಷೆ ಆರಿಸಿ</p>
        <ul className="space-y-3">
          {LANGUAGE_OPTIONS.map((l) => (
            <li key={l.code}>
              <button
                type="button"
                lang={l.code}
                onClick={() => chooseLang(l.code)}
                className="flex min-h-[76px] w-full items-center gap-4 rounded-xl border border-line bg-surface px-4 text-left shadow-card transition-colors hover:border-forest focus-visible:border-forest dark:shadow-none"
              >
                <span className="min-w-0 flex-1">
                  <span className="block text-2xl font-bold leading-tight">{l.label}</span>
                  <span className="block text-sm text-ink-muted" lang="en">{l.english}</span>
                </span>
                <ChevronRight className="h-6 w-6 shrink-0 text-forest" aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      </div>
    </main>
  );
}
