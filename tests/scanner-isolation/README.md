# Network-isolated Scanner demo

This check runs the committed Scanner and all six CampusConnect pages inside
one Docker container. The fixture binds to container loopback. No ports are
published and the container has only the loopback network interface. The
check asserts the interface state and compares live Chromium results with
the seeded axe findings.

From the repository root:

```sh
build_dir="$(mktemp -d)"
git archive HEAD scanner demo-website | tar -x -C "$build_dir"
docker build -f tests/scanner-isolation/Dockerfile -t resolvr-scanner-isolation:local "$build_dir"
curl -fsSL https://raw.githubusercontent.com/microsoft/playwright/v1.65.2/utils/docker/seccomp_profile.json \
  -o "$build_dir/seccomp_profile.json"
docker run --pull never --rm --network none \
  --security-opt "seccomp=$build_dir/seccomp_profile.json" \
  --mount "type=bind,source=$PWD/tests/scanner-isolation/check.mjs,target=/demo/check.mjs,readonly" \
  resolvr-scanner-isolation:local node /demo/check.mjs
```

The image build downloads the browser image and package dependencies. The
test run itself uses only local fixtures and does not require external
network access. Keep the Playwright image tag aligned with the locked
Playwright dependency and the profile URL. The [published Playwright profile](https://playwright.dev/docs/docker) allows Chromium to start with its sandbox enabled.

This verifies the offline demo deployment. A deployment that must scan
external websites needs its own approved network policy.
