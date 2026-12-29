export type ResolvedUiLang = 'en' | 'es';

export type UiCopy = {
  now: string;
  next: string;
  firstLine: string;
  upNext: string;
  lastLine: string;
  startsIn: (seconds: number) => string;
  lineOf: (current: number, total: number) => string;
  practiceMode: string;
  stanza: (index: number) => string;
  singAlong: string;
  practiceHint: string;
  end: string;
  practiceComplete: string;
  practiceEndTitle: string;
  practiceEndHint: string;
};

const EN_COPY: UiCopy = {
  now: 'Now',
  next: 'Next',
  firstLine: 'First line',
  upNext: 'Up next',
  lastLine: 'Last line',
  startsIn: (seconds) => `Starts in ${seconds}s`,
  lineOf: (current, total) => `Line ${current} / ${total}`,
  practiceMode: 'Practice mode',
  stanza: (index) => `Stanza ${index}`,
  singAlong: 'Sing along — word by word',
  practiceHint: 'Watch each word light up and enter right on the beat.',
  end: 'End',
  practiceComplete: 'Practice complete',
  practiceEndTitle: 'You reached the end.',
  practiceEndHint: 'Run the final stanza once more without looking at the timing.',
};

const ES_COPY: UiCopy = {
  now: 'Ahora',
  next: 'Sigue',
  firstLine: 'Primera línea',
  upNext: 'Ya viene',
  lastLine: 'Última línea',
  startsIn: (seconds) => `Empieza en ${seconds}s`,
  lineOf: (current, total) => `Línea ${current} / ${total}`,
  practiceMode: 'Modo práctica',
  stanza: (index) => `Estrofa ${index}`,
  singAlong: 'Canta palabra por palabra',
  practiceHint: 'Sigue el brillo en cada palabra para entrar justo a tiempo.',
  end: 'Fin',
  practiceComplete: 'Práctica completa',
  practiceEndTitle: 'Llegaste al final.',
  practiceEndHint: 'Repite la última estrofa una vez más sin mirar el tiempo.',
};

export const resolveUiLanguage = (
  setting: 'auto' | 'en' | 'es',
  trackLanguage?: string,
): ResolvedUiLang => {
  if (setting === 'en' || setting === 'es') {
    return setting;
  }
  const normalized = (trackLanguage ?? '').toLowerCase();
  if (normalized.startsWith('es') || normalized.includes('spanish') || normalized.includes('español')) {
    return 'es';
  }
  return 'en';
};

export const getUiCopy = (lang: ResolvedUiLang): UiCopy => {
  return lang === 'es' ? ES_COPY : EN_COPY;
};
