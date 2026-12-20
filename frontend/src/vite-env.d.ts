/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_URL?: string;
  readonly VITE_MAP_LAT?: string;
  readonly VITE_MAP_LON?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
