import type { BrowserContext, Route } from "playwright";
import type { ScanOptions } from "./types.js";

export function approvedNavigation(url: URL, origin: string, prefix: string): boolean {
  if (!["http:", "https:"].includes(url.protocol) || url.origin !== origin ||
      url.username || url.password) return false;

  try {
    const path = decodeURIComponent(url.pathname);
    if (/[\\\\%]/.test(path) || path.split("/").some((part) => part === "." || part === "..")) {
      return false;
    }
    return prefix === "/" || path === prefix || path.startsWith(prefix + "/");
  } catch {
    return false;
  }
}

export async function restrictNavigation(
  context: BrowserContext, start: URL, pathPrefix: string | undefined, timeout: number,
  offlineAssets?: ScanOptions["offlineAssets"],
): Promise<{ blocked: () => string | undefined; dispose: () => Promise<void> }> {
  const prefix = (pathPrefix ?? "/").replace(/\/+$/, "") || "/";
  if (!prefix.startsWith("/") || /[?#%\\\\]/.test(prefix)) {
    throw new Error("Scope path must be a plain absolute URL path");
  }
  if (!approvedNavigation(start, start.origin, prefix)) {
    throw new Error("Start URL is outside the approved navigation scope");
  }

  let blocked: string | undefined;
  const handler = async (route: Route) => {
    const request = route.request();
    const isDocument = request.isNavigationRequest();
    if (request.method() !== "GET" ||
        !approvedNavigation(new URL(request.url()), start.origin, isDocument ? prefix : "/")) {
      if (isDocument) blocked = "Navigation blocked by approved origin, path, or method";
      await route.abort();
      return;
    }

    if (offlineAssets) {
      const asset = offlineAssets.get(request.url());
      if (!asset) {
        await route.abort();
        return;
      }
      await route.fulfill({
        ...asset,
        headers: {
          "content-security-policy": "default-src 'none'; style-src 'self' 'unsafe-inline'; img-src 'self'; form-action 'none'",
        },
      });
      return;
    }

    // Playwright does not route every hop of a browser redirect chain.
    try {
      const response = await route.fetch({ maxRedirects: 0, timeout });
      try {
        if ([301, 302, 303, 307, 308].includes(response.status()) && response.headers().location) {
          if (isDocument) blocked = "HTTP redirect blocked in scoped scans; use the final approved URL";
          await route.abort();
        } else {
          await route.fulfill({ response });
        }
      } finally {
        await response.dispose();
      }
    } catch {
      await route.abort().catch(() => {});
    }
  };
  await context.route("**/*", handler);
  return { blocked: () => blocked, dispose: () => context.unroute("**/*", handler) };
}
