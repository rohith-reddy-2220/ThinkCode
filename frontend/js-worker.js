self.onmessage = (e) => {
  const logs = [];
  const fmt = (args) =>
    args
      .map((x) => {
        if (typeof x === "string") return x;
        try { return JSON.stringify(x); } catch (_) { return String(x); }
      })
      .join(" ");
  const fakeConsole = {
    log: (...a) => logs.push(fmt(a)),
    info: (...a) => logs.push(fmt(a)),
    warn: (...a) => logs.push(fmt(a)),
    error: (...a) => logs.push(fmt(a)),
  };

  // Block network access inside the sandbox
  for (const name of ["fetch", "XMLHttpRequest", "WebSocket", "importScripts"]) {
    try { self[name] = undefined; } catch (_) {}
  }

  try {
    new Function("console", e.data.code)(fakeConsole);
    self.postMessage({ type: "result", ok: true, output: logs.join("\n") });
  } catch (err) {
    const msg = err && err.name ? err.name + ": " + err.message : String(err);
    self.postMessage({ type: "result", ok: false, output: logs.concat([msg]).join("\n") });
  }
};