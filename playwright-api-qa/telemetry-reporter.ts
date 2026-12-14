import type { FullConfig, Reporter, TestCase, TestResult } from '@playwright/test/reporter';
import { randomUUID } from 'node:crypto';
import { mkdirSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { caseId } from './fixtures/case-id';

const STATUS = {
  passed: 'passed', failed: 'failed', skipped: 'skipped',
  timedOut: 'timed_out', interrupted: 'interrupted',
} as const;

const newId = (prefix: string) => `${prefix}_${randomUUID().replace(/-/g, '')}`;

/** Writes contract records only: titles, errors and tokens are never copied. */
export default class TelemetryReporter implements Reporter {
  private readonly started = new Date().toISOString();
  private readonly results: object[] = [];
  private readonly executionId = process.env.QA_EXECUTION_ID!;

  constructor(private readonly options: { telemetryDir: string }) {}

  private record(eventType: string, fields: object) {
    return {
      schema_version: '1.0.0', event_id: newId('evt'), event_type: eventType,
      event_timestamp_utc: new Date().toISOString(), execution_id: this.executionId,
      producer: 'playwright_qa', data_origin: 'measured', ...fields,
    };
  }

  onBegin(_config: FullConfig) {}

  onTestEnd(test: TestCase, result: TestResult) {
    const project = test.parent.project()!;
    const suite = path.relative(project.testDir, test.location.file)
      .replace(/\\/g, '/').replace(/\.spec\.ts$/, '');
    const status = STATUS[result.status];
    this.results.push(this.record('test_result', {
      result_id: newId('res'),
      test_suite: `${project.name}/${suite}`,
      test_case_id: caseId(test.title),
      attempt: result.retry + 1,
      browser: project.name === 'chromium' ? 'chromium' : null,
      test_status: status,
      duration_ms: Math.max(0, result.duration),
      error_category: status === 'failed' ? 'assertion' : status === 'timed_out' ? 'timeout' : null,
    }));
  }

  onEnd() {
    const run = this.record('run', {
      module_name: 'playwright_api_qa',
      application_id: process.env.APPLICATION_ID ?? 'demo_support',
      environment: process.env.APP_ENV ?? (process.env.CI ? 'ci' : 'local'),
      application_version: process.env.APPLICATION_VERSION ?? '0.1.0',
      git_commit: process.env.GITHUB_SHA ?? null,
      started_at_utc: this.started,
      ended_at_utc: new Date().toISOString(),
    });
    const folder = path.join(this.options.telemetryDir, this.executionId);
    mkdirSync(folder, { recursive: true });
    writeFileSync(path.join(folder, 'playwright_qa.jsonl'),
      [run, ...this.results].map((r) => JSON.stringify(r)).join('\n') + '\n', 'utf-8');
  }
}
