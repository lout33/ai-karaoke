export type LyricWord = {
  text: string;
  start: number;
  end: number;
};

export type LyricLine = {
  text: string;
  start: number;
  end: number;
  displayStart: number;
  displayEnd: number;
  words: LyricWord[];
};

export type KaraokeManifest = {
  version?: number;
  slug: string;
  title: string;
  artist?: string;
  sourceUrl?: string;
  language?: string;
  duration: number;
  instrumentalFile: string;
  vocalsFile?: string | null;
  paragraphStarts?: number[];
  lyrics: LyricLine[];
};

export type ActiveSongPointer = {
  manifestPath: string;
  slug?: string;
  title?: string;
  artist?: string;
};
