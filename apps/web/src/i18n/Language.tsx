import { createContext, useContext, useEffect, useLayoutEffect, useState, type ReactNode } from 'react';
import vi from './vi.json';
import { readPreference } from '@/services/preferences';

type Language = 'vi' | 'en';
const preference = 'clearway.language';
const LanguageContext = createContext<{language: Language; select: (next: Language) => void}>({
  language: 'vi',
  select: () => {},
});

function readLanguage(): Language {
  return readPreference(preference) === 'en' ? 'en' : 'vi';
}

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [language, setLanguage] = useState(readLanguage);
  useLayoutEffect(() => {
    document.documentElement.lang = language;
    document.title = language === 'vi'
      ? 'ClearWay AI — Bản sao số điều phối giao thông'
      : 'ClearWay AI — Traffic Control Digital Twin';
  }, [language]);
  useEffect(() => {
    function sync(event: StorageEvent) {
      if (!event.key || event.key === preference) setLanguage(readLanguage());
    }
    window.addEventListener('storage', sync);
    return () => window.removeEventListener('storage', sync);
  }, []);
  function select(next: Language) {
    setLanguage(next);
    try {
      localStorage.setItem(preference, next);
    } catch {
      // Language changes still work in tabs without persistent storage.
    }
  }
  return <LanguageContext.Provider value={{ language, select }}>{children}</LanguageContext.Provider>;
}

const messages = new Map(Object.entries(vi));
const normalize = (key: string) => key.toLowerCase().replace(/_/g, ' ');
const normalized = new Map([...messages].map(([key, value]) => [normalize(key), value]));
const english = new Map([
  ['SERVER_RESTART', 'Server restarted'],
  ['WS_DISCONNECTED', 'Mission stream disconnected'],
  ['WRITE_ABORTED', 'Mission update could not be saved'],
  ['MAX_HOLD_REACHED', 'Maximum hold reached'],
  ['MODEL_TIMEOUT', 'Prediction timed out'],
  ['SOLVER_UNAVAILABLE', 'Optimizer unavailable'],
  ['GPS_LOST', 'GPS unavailable'],
  ['SENSOR_INCONSISTENCY', 'Conflicting sensor data'],
  ['CAMERA_STALE', 'Camera observation unavailable or stale'],
  ['EVENT_EXPIRED', 'Event expired'],
  ['Cân nhắc đường', 'Consider taking'],
  ['Có xe ưu tiên. Tuân thủ đèn tín hiệu và hướng dẫn của lực lượng chức năng.', 'Priority vehicle approaching. Follow traffic signals and instructions from officials.'],
]);

function translate(value: string, language: Language) {
  const key = value.trim();
  if (!key) return value;
  const text = language === 'en' ? english.get(key)
    : messages.get(key) ?? normalized.get(normalize(key));
  return text === undefined ? value : value.replace(key, () => text);
}

// Only translate rendered labels. Keep numbers, absent observations and React elements intact.
export function useTranslation() {
  const { language } = useContext(LanguageContext);
  return function tr<T>(value: T) {
    return typeof value === 'string' ? translate(value, language) : value;
  };
}

export function LanguageSwitch() {
  const { language, select } = useContext(LanguageContext);
  return (
    <div className="language-switch" role="group" aria-label={language === 'vi' ? 'Ngôn ngữ' : 'Language'}>
      {(['vi','en'] as const).map(code => {
        const name = code === 'vi' ? 'Tiếng Việt' : 'English';
        return <button key={code} lang={code} type="button" title={name} aria-label={name}
          aria-pressed={language === code} onClick={() => select(code)}>{code.toUpperCase()}</button>;
      })}
    </div>
  );
}
