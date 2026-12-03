<script lang="ts">
  // M1-03 spike: no user-facing copy, only raw check results (ADR-009 applies from M1-23 on).
  const token = location.hash.slice(1);
  const auth = { Authorization: `Bearer ${token}` };
  let result: Record<string, unknown> = $state({});

  async function run() {
    const t0 = performance.now();
    const health = await fetch('/api/health', { headers: auth }).then((r) => r.json());
    const unauth = (await fetch('/api/health')).status;
    const decompress = await fetch('/api/spike/decompress', { headers: auth }).then((r) => r.json());
    result = { health, unauth, decompress, userAgent: navigator.userAgent, ms: performance.now() - t0 };
    await fetch('/api/spike/report', {
      method: 'POST',
      headers: { ...auth, 'Content-Type': 'application/json' },
      body: JSON.stringify(result),
    });
  }
  run();
</script>

<main>
  <pre>{JSON.stringify(result, null, 2)}</pre>
</main>
