import { basename } from 'node:path';

export default function globalSetup() {
  // Refuse direct execution against a dev database or a real LLM.
  const raw = process.env.DUT_DATABASE_URL ?? '';
  const url = new URL(raw);
  if (!raw.startsWith('postgresql+psycopg://') || raw.includes('?') || raw.includes('#')
    || url.protocol !== 'postgresql+psycopg:' || url.search || url.hash
    || url.hostname !== '127.0.0.1' || url.port !== '5438' || url.pathname !== '/dutlearn'
    || process.env.COMPOSE_PROJECT_NAME !== 'dut_e2e'
    || process.env.DUT_LLM_BASE_URL !== 'http://127.0.0.1:11500/v1'
    || process.env.DUT_LLM_PROVIDER !== 'openai' || process.env.DUT_LLM_MODEL !== 'e2e-fake'
    || !basename(process.env.DUT_DATA_DIR ?? '').startsWith('dut-e2e-')
    || !Number.isFinite(Number(process.env.DUT_MIN_SCORE_DENSE)) || !process.env.DUT_MIN_SCORE_DENSE) {
    throw new Error('Chạy scripts/e2e.ps1 để dùng DB, LLM và ngưỡng riêng của E2E.');
  }
}
