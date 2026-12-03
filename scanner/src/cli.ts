/**
 * Command-line interface for the Resolvr Accessibility Scanner.
 * Supports single-page scans and bounded crawls.
 */

import yargs from "yargs";
import { hideBin } from "yargs/helpers";
import { crawlAndScan, scanSingleUrl } from "./crawler.js";
import { writeFileSync } from "fs";
import { ScanOptions, CrawlOptions, PageScanResult, CrawlResult } from "./types.js";

interface CliOptions {
  url: string;
  output?: string;
  timeout?: number;
  waitUntil?: "load" | "domcontentloaded" | "networkidle" | "commit";
  maxPages?: number;
  maxDepth?: number;
  totalTimeout?: number;
  sameOrigin?: boolean;
  scopePath?: string;
  readySelector?: string;
  screenshotDir?: string;
  include?: string[];
  exclude?: string[];
  crawl?: boolean;
  single?: boolean;
  verbose?: boolean;
}

function formatDuration(ms: number): string {
  if (ms < 1000) return `${ms}ms`;
  return `${(ms / 1000).toFixed(2)}s`;
}

function printScanResult(result: PageScanResult, verbose: boolean = false): void {
  console.log(`\n📄 ${result.url}`);
  console.log(`   Duration: ${formatDuration(result.scanDurationMs)}`);

  if (result.error) {
    console.log(`   ❌ Error: ${result.error}`);
    return;
  }

  if (!result.result) {
    console.log(`   ⚠️  No result`);
    return;
  }

  const violations = result.result.violations?.length || 0;
  const incomplete = result.result.incomplete?.length || 0;
  const inapplicable = result.result.inapplicable?.length || 0;

  console.log(`   Violations: ${violations} | Incomplete: ${incomplete} | Inapplicable: ${inapplicable}`);

  if (verbose && result.result.violations) {
    for (const violation of result.result.violations) {
      console.log(`   🔴 ${violation.id} (${violation.impact || "unknown"}) - ${violation.nodes?.length || 0} nodes`);
      if (violation.nodes) {
        for (const node of violation.nodes.slice(0, 3)) {
          console.log(`      Target: ${node.target.join(" > ")}`);
          console.log(`      HTML: ${node.html.slice(0, 100)}${node.html.length > 100 ? "..." : ""}`);
        }
        if (violation.nodes.length > 3) {
          console.log(`      ... and ${violation.nodes.length - 3} more nodes`);
        }
      }
    }
  }
}

function printCrawlResult(result: CrawlResult, verbose: boolean = false): void {
  const totalDuration = result.endTime.getTime() - result.startTime.getTime();

  console.log(`\n🕷️  Crawl Complete: ${result.baseUrl}`);
  console.log(`   Total URLs discovered: ${result.totalPages}`);
  console.log(`   Pages scanned: ${result.scannedPages}`);
  console.log(`   Pages failed: ${result.failedPages}`);
  console.log(`   Total duration: ${formatDuration(totalDuration)}`);

  let totalViolations = 0;
  for (const page of result.pages) {
    if (page.result?.violations) {
      totalViolations += page.result.violations.length;
    }
  }
  console.log(`   Total violations found: ${totalViolations}`);

  if (verbose) {
    console.log("\n📋 Page Details:");
    for (const page of result.pages) {
      printScanResult(page, true);
    }
  }
}

async function main(): Promise<void> {
  const argv = await yargs(hideBin(process.argv))
    .usage("Usage: $0 <url> [options]")
    .command(
      "scan [url]",
      "Scan a single page or crawl a site",
      (yargs) => {
        return yargs
          .positional("url", {
            describe: "URL to scan",
            type: "string",
            demandOption: true,
          })
          .option("output", {
            alias: "o",
            describe: "Output file path (JSON)",
            type: "string",
          })
          .option("timeout", {
            alias: "t",
            describe: "Total scan time per page in ms",
            type: "number",
            default: 30000,
          })
          .option("waitUntil", {
            alias: "w",
            describe: "Wait condition for page load",
            type: "string",
            choices: ["load", "domcontentloaded", "networkidle", "commit"],
            default: "networkidle",
          })
          .option("maxPages", {
            alias: "m",
            describe: "Maximum pages to scan (crawl mode)",
            type: "number",
            default: 8,
          })
          .option("maxDepth", {
            describe: "Maximum link depth, with the start page at depth 0",
            type: "number",
            default: 2,
          })
          .option("totalTimeout", {
            describe: "Total crawl budget in ms",
            type: "number",
            default: 120000,
          })
          .option("scopePath", {
            describe: "Approved URL path prefix (default: entire origin)",
            type: "string",
          })
          .option("readySelector", {
            describe: "Wait for a visible element before scanning",
            type: "string",
          })
          .option("screenshotDir", {
            describe: "Directory for optional PNG screenshots",
            type: "string",
          })
          .option("sameOrigin", {
            alias: "s",
            describe: "Restrict crawl to same origin",
            type: "boolean",
            default: true,
          })
          .option("include", {
            alias: "i",
            describe: "URL patterns to include (substring or regex)",
            type: "array",
            default: [],
          })
          .option("exclude", {
            alias: "e",
            describe: "URL patterns to exclude (substring or regex)",
            type: "array",
            default: [],
          })
          .option("crawl", {
            alias: "c",
            describe: "Enable multi-page crawl mode",
            type: "boolean",
            default: false,
          })
          .option("single", {
            describe: "Force single-page scan (default)",
            type: "boolean",
            default: false,
          })
          .option("verbose", {
            alias: "v",
            describe: "Verbose output",
            type: "boolean",
            default: false,
          });
      },
      async (argv) => {
        const options: CliOptions = {
          url: argv.url as string,
          output: argv.output as string | undefined,
          timeout: argv.timeout as number,
          waitUntil: argv.waitUntil as any,
          maxPages: argv.maxPages as number,
          maxDepth: argv.maxDepth,
          totalTimeout: argv.totalTimeout,
          sameOrigin: argv.sameOrigin as boolean,
          scopePath: argv.scopePath,
          readySelector: argv.readySelector,
          screenshotDir: argv.screenshotDir,
          include: argv.include as string[],
          exclude: argv.exclude as string[],
          crawl: argv.crawl as boolean,
          single: argv.single as boolean,
          verbose: argv.verbose as boolean,
        };

        const isCrawl = options.crawl && !options.single;
        let result: PageScanResult | CrawlResult;

        console.log(`\n🔍 Resolvr Accessibility Scanner v0.1.0`);
        console.log(`   Target: ${options.url}`);
        console.log(`   Mode: ${isCrawl ? "Crawl" : "Single page"}`);

        if (isCrawl) {
          const crawlOptions: CrawlOptions = {
            url: options.url,
            timeout: options.timeout,
            waitUntil: options.waitUntil,
            scopePath: options.scopePath,
            readySelector: options.readySelector,
            screenshotDir: options.screenshotDir,
            maxPages: options.maxPages,
            maxDepth: options.maxDepth,
            totalTimeout: options.totalTimeout,
            sameOrigin: options.sameOrigin,
            includePatterns: options.include,
            excludePatterns: options.exclude,
          };
          result = await crawlAndScan(crawlOptions);
          printCrawlResult(result, options.verbose);
        } else {
          const scanOptions: ScanOptions = {
            url: options.url,
            timeout: options.timeout,
            waitUntil: options.waitUntil,
            scopePath: options.scopePath,
            readySelector: options.readySelector,
            screenshotDir: options.screenshotDir,
          };
          result = await scanSingleUrl(scanOptions);
          printScanResult(result, options.verbose);
        }

        // Write output if requested
        if (options.output) {
          writeFileSync(options.output, JSON.stringify(result, null, 2));
          console.log(`\n💾 Results written to ${options.output}`);
        }

        // Exit with error code if scan failed
        if (!isCrawl && (result as PageScanResult).error) {
          process.exit(1);
        }
        if (isCrawl && ((result as CrawlResult).timedOut || ((result as CrawlResult).failedPages > 0 && (result as CrawlResult).scannedPages === 0))) {
          process.exit(1);
        }
      }
    )
    .demandCommand(1, "You must specify a command")
    .help()
    .strict()
    .parse();
}

main().catch((error) => {
  console.error("❌ Fatal error:", error);
  process.exit(1);
});
