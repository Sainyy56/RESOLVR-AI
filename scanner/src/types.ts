import type { AxeResults, RunOptions } from "axe-core";

export type AxeResult = AxeResults;

export interface ScanOptions {
  url: string;
  /** Trusted packaged assets only. Missing requests are blocked without network access. */
  offlineAssets?: ReadonlyMap<string, { body: string; contentType: string }>;
  timeout?: number;
  scopePath?: string;
  readySelector?: string;
  screenshotDir?: string;
  waitUntil?: "load" | "domcontentloaded" | "networkidle" | "commit";
  axeOptions?: RunOptions;
}

export interface CrawlOptions extends ScanOptions {
  maxPages?: number;
  maxDepth?: number;
  totalTimeout?: number;
  sameOrigin?: boolean;
  includePatterns?: string[];
  excludePatterns?: string[];
}

export interface PageScanResult {
  url: string;
  result: AxeResult | null;
  error?: string;
  scanDurationMs: number;
  pageState?: {
    scannedUrl: string;
    title: string;
    viewport: { width: number; height: number } | null;
    waitUntil: NonNullable<ScanOptions["waitUntil"]>;
    readySelector?: string;
  };
  screenshotPath?: string;
}

export interface CrawlResult {
  baseUrl: string;
  pages: PageScanResult[];
  totalPages: number;
  scannedPages: number;
  failedPages: number;
  timedOut: boolean;
  startTime: Date;
  endTime: Date;
}
