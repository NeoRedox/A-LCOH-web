// k6 baseline — A_LCOH.
// Escenario: 10 cálculos LCOH concurrentes durante 1 minuto.
// Spec: docs/superpowers/specs/2026-05-02-pipeline-dev-hml-prod-design.md §6.1 #9
// Cadencia: semanal en HML + en `jpfpipectl promote` cuando el cambio toca hot-path.

import http from 'k6/http';
import { check, sleep } from 'k6';

export const options = {
  scenarios: {
    lcoh_health: {
      executor: 'constant-vus',
      vus: 10,
      duration: '1m',
    },
  },
  thresholds: {
    // Baseline objetivo — ajustar tras primera corrida real (ver README.md).
    http_req_duration: ['p(95)<2000'],   // p95 < 2s
    http_req_failed: ['rate<0.01'],       // <1% errores
  },
};

const BASE_URL = __ENV.LCOH_BASE_URL || 'http://lcoh-web:8000';

export default function () {
  // Por ahora /health (no requiere auth ni payload). Cuando los tests E2E
  // browser estén estables, reemplazar por flujo de cálculo LCOH realista.
  const res = http.get(`${BASE_URL}/health`);
  check(res, {
    'status 200': (r) => r.status === 200,
  });
  sleep(0.5);
}
