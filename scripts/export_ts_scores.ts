/**
 * Parity oracle: scores tests/fixtures/jobs.json with the real TypeScript scoreJob and writes
 * tests/fixtures/ts_expected.json, which tests/test_scoring_parity.py compares against.
 * Only reads ../jobs-scraper-ai. Run from jobs-analyzer-api/:
 *   ../jobs-scraper-ai/node_modules/.bin/tsx scripts/export_ts_scores.ts
 */
import { readFileSync, writeFileSync } from "node:fs";
import { scoreJob } from "../../jobs-scraper-ai/lib/scoring.js";

interface FixtureJob {
  id: string;
  title: string;
  company: string;
  location: string;
  description: string;
}

const jobs = JSON.parse(readFileSync("tests/fixtures/jobs.json", "utf-8")) as FixtureJob[];
const markets = ["brazil", "intl"] as const;

const expected: Record<string, Record<string, unknown>> = {};
for (const job of jobs) {
  expected[job.id] = {};
  for (const market of markets) {
    const stored = { ...job, url: "", salary: "", postedAt: "", applicants: "", scrapedAt: "", searchQuery: "" };
    const result = scoreJob(stored, market);
    expected[job.id][market === "intl" ? "international" : market] = result && {
      score: result.score,
      track: result.track,
      frontendScore: result.frontendScore,
      backendScore: result.backendScore,
      matchedKeywords: result.matchedKeywords,
    };
  }
}

writeFileSync("tests/fixtures/ts_expected.json", JSON.stringify(expected, null, 2) + "\n");
console.log(`Wrote expectations for ${jobs.length} jobs x ${markets.length} markets`);
