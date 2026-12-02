import type { AxeResults, RunOptions } from "axe-core";

export type AxeResult = AxeResults;

export interface ScanOptions {
  url: string;
  timeout?: number;
  waitUntil?: "load" | "domcontentloaded" | "networkidle" | "commit";
  axeOptions?: RunOptions;
}

export interface CrawlOptions extends ScanOptions {
  maxPages?: number;
  sameOrigin?: boolean;
  includePatterns?: string[];
  excludePatterns?: string[];
}

export interface PageScanResult {
  url: string;
  result: AxeResult | null;
  error?: string;
  scanDurationMs: number;
}

export interface CrawlResult {
  baseUrl: string;
  pages: PageScanResult[];
  totalPages: number;
  scannedPages: number;
  failedPages: number;
  startTime: Date;
  endTime: Date;
}
