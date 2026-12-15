// CloudFront Functions JS 2.0. Keep the static response independent of EB and RDS.
import cf from 'cloudfront';
const store = cf.kvs();

async function handler(event) {
    const request = event.request;
    // The probe accepts no parameters/credentials and returns only an opaque identity.
    if (request.method === 'GET' && request.uri === '/__cutover__/probe') return request;
    // A brand-new store is off until the operator arms it. A failed read of an
    // existing switch throws (edge fails closed) rather than opening traffic.
    if (!(await store.exists('planned-maintenance'))) return request;
    if ((await store.get('planned-maintenance')) === 'off') return request;
    const api = request.uri.startsWith('/api/') || request.uri.startsWith('/mcp') || request.uri === '/health/';
    return {
        statusCode: 503,
        statusDescription: 'Service Unavailable',
        headers: {'cache-control': {value: 'no-store'}, 'retry-after': {value: '60'},
                  'content-type': {value: api ? 'application/json' : 'text/html; charset=utf-8'}},
        body: api ? '{"status":"maintenance"}' : '<!doctype html><html lang="en"><title>Mimir is being updated</title><h1>Mimir is down for an update</h1><p>Please try again shortly.</p></html>'
    };
}
