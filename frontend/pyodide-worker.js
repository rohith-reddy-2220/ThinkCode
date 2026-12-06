importScripts("https://cdn.jsdelivr.net/pyodide/v0.26.4/full/pyodide.js");

let py = null;

self.onmessage = async (e) => {
  try {
    if (!py) {
      py = await loadPyodide();
      self.postMessage({ type: "ready" });
    }
    py.runPython("import sys, io\nsys.stdout = io.StringIO()\nsys.stderr = sys.stdout");
    try {
      py.runPython(e.data.code);
      const out = py.runPython("sys.stdout.getvalue()");
      self.postMessage({ type: "result", ok: true, output: out });
    } catch (err) {
      const partial = py.runPython("sys.stdout.getvalue()");
      self.postMessage({ type: "result", ok: false, output: partial + String(err) });
    }
  } catch (err) {
    self.postMessage({ type: "result", ok: false, output: "Could not load Python: " + err });
  }
};