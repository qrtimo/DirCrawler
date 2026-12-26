# <div align="center">DirCrawler</div>

<div align="center">

### The Ultimate Evasion-First Directory & Endpoint Crawler

**Uncover hidden directories, dynamic API routes, and forgotten endpoints without triggering modern WAFs or falling into spider traps.**


</div>

---

##  Overview

Traditional directory crawlers were designed for a different web.

Modern applications rely heavily on JavaScript, asynchronous API calls, client-side routing, and aggressive bot protection from providers such as Cloudflare, Akamai, DataDome, and Kasada. Static crawlers that simply request pages and brute-force wordlists often miss entire sections of an application—or get blocked before meaningful enumeration even begins.

**DirCrawler** takes a fundamentally different approach.

Instead of blindly guessing endpoints, DirCrawler **reads the application** using a dual-engine architecture:

- **Stealth HTTP Engine** powered by `curl_cffi` for high-speed reconnaissance while closely matching modern browser network behavior.
- **Headless Browser Engine** powered by Playwright to execute JavaScript, observe runtime behavior, and intercept dynamically generated API requests that traditional regex-based crawlers never discover.

The result is significantly deeper application coverage while minimizing unnecessary requests and reducing the likelihood of triggering modern WAFs.

---

> **⚠️ Disclaimer**
>
> DirCrawler is intended **strictly for authorized security testing, internal assessments, and legitimate bug bounty programs.**
>
> Never scan systems without explicit permission.
>
> Created by **qrtim**.
>
> The author assumes **no responsibility or liability** for misuse or damage resulting from this software.

---

#  Advanced Bypasses & Evasion

Modern defenses require modern reconnaissance.

## TLS Fingerprint Impersonation

DirCrawler leverages **curl_cffi** to closely emulate modern browser TLS handshakes rather than exposing the fingerprints commonly associated with automation libraries.

---

## HTTP/2 Enforcement

Whenever supported, requests utilize **HTTP/2** to better match contemporary browser behavior and reduce protocol anomalies commonly associated with automated scanners.

---

## Dynamic JavaScript Network Interception

Static parsing only tells part of the story.

DirCrawler executes JavaScript inside Playwright while intercepting:

- Fetch API
- XMLHttpRequest
- Runtime-generated API calls
- Dynamically concatenated endpoints

This enables discovery of routes that never appear inside static HTML or JavaScript source code.

---

## Behavioral Pacing

Instead of fixed delays, DirCrawler introduces human-like timing using an **80/20 Poisson-inspired pacing model**:

- ~80% rapid navigation
- ~20% natural reading pauses

This produces less predictable interaction patterns compared to traditional crawlers.

---

## Soft 404 Elimination

Many applications return:

```
HTTP 200 OK
Page Not Found
```

instead of proper 404 responses.

DirCrawler automatically fingerprints invalid pages using:

- Page title
- Content length

Known "soft 404" responses are filtered before reporting results, dramatically reducing false positives.

---

#  Smart Proxy Infrastructure

Large-scale reconnaissance requires resilient proxy management.

## Flexible Input

Supports:

- Single proxy via CLI
- Bulk proxy lists
- Automatic rotation

---

## Format Agnostic

Accepts:

```
http://host:port
https://host:port
socks5://host:port
ip:port
```

With or without authentication.

---

## Session Stickiness

For each target domain, DirCrawler maintains proxy affinity to preserve:

- Session cookies
- WAF clearance cookies
- Domain trust

This helps maintain continuity during longer scans.

---

## Automatic Failover

If a proxy begins returning responses such as:

- 403
- 429

DirCrawler automatically:

- Marks the proxy unhealthy
- Places it into a cooldown period
- Switches to another available proxy

allowing scans to continue with minimal interruption.

---

#  Installation

```bash
git clone https://github.com/yourusername/DirCrawler.git

cd DirCrawler

chmod +x install.sh

./install.sh
```

The installer automatically:

- Creates an isolated Python virtual environment
- Installs all required Python dependencies
- Downloads the Playwright Chromium browser
- Configures the executable in your system `PATH`

Once installation completes, DirCrawler can be launched globally from anywhere:

```bash
dircrawler
```

---

#  Usage & Examples

## Basic Directory Scan

(Default crawl depth: **2**)

```bash
dircrawler -u https://target.com
```

---

## Deep Scan with Proxy Rotation & Full Scope

```bash
dircrawler \
-u https://target.com \
--depth 5 \
--full-scope \
--proxy-file proxies.txt
```

---

## Quiet Mode

Designed for pipelines such as:

- httpx
- nuclei
- custom automation

```bash
dircrawler -u https://target.com -q
```

---

## CLI Arguments

| Argument | Description |
|-----------|-------------|
| `-u` | Target URL |
| `--depth` | Crawl depth |
| `--full-scope` | Discovers endpoints along with the default directories and API |
| `--proxy` | Use a single proxy |
| `--proxy-file` | Load multiple proxies from a text file |
| `-o` | Export results to file |
| `-q` | Quiet output mode |

---

#  Terminal UI & Display Output

## Startup Configuration Box

Before scanning begins, DirCrawler presents a concise overview of the active configuration:

```
──────────────────────────────────────────────
 Target
 Depth
 Scope
 Active Proxies
 Threads
 Stealth Delay Profile
──────────────────────────────────────────────
```

This allows operators to verify scan parameters before any requests are sent.

---

## Results Table

Results are displayed in a structured, colorized table.

### Status Colors

| Status | Color |
|----------|--------|
| 2xx | 🟢 Green |
| 3xx | 🔵 Blue |
| 4xx | 🟡 Yellow |
| 5xx | 🔴 Red |

Each entry includes:

- HTTP Status
- Source
- Type
- URL

Example:

| Status | Source | Type | URL |
|----------|----------|------|------|
| 200 | HTML | DIR | /admin |
| 200 | JS | API | /api/v2/users |
| 302 | ROBOTS | DIR | /dashboard |

---

#  Under the Hood

DirCrawler follows a structured five-phase reconnaissance pipeline.

---

## Phase 0 — Initial Harvest

Initial discovery sources:

- robots.txt
- sitemap.xml

These often expose valuable administrative or forgotten paths before crawling begins.

---

## Phase 1 — Deep Runtime Execution

Playwright launches a real browser session to:

- Execute JavaScript
- Trigger SPA navigation
- Observe runtime behavior
- Intercept network requests

This phase reveals dynamically generated endpoints invisible to static analysis.

---

## Phase 2 — Fast HTTP Mapping

The lightweight HTTP engine rapidly maps the application's surface by collecting:

- Internal links
- External references
- JavaScript assets
- Static resources

without incurring the overhead of a full browser.

---

## Phase 4 — HTTP Verification

Every discovered endpoint is validated using stealth HTTP requests.

Responses are processed through the Soft 404 detection engine to eliminate custom error pages and reduce false positives.

---

## Phase 5 — Export

Finally, results undergo:

- Scope filtering
- Deduplication
- Normalization

before being exported into TXT output for integration with downstream tooling.

---

#  Configuration

Advanced users can customize DirCrawler using the `config.yaml` file.

Configurable options include:

- Stealth delay profiles
- TLS impersonation profiles
- User-Agent pools
- SSRF blacklist rules
- Spider trap regular expressions
- Runtime crawling behavior
- Export preferences

---




<div align="center">

**DirCrawler**

*Stealth-first reconnaissance for modern web applications.*

Built for offensive security researchers, penetration testers, and bug bounty hunters.

</div>
