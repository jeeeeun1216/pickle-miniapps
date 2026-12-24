OCR assets bundled with my-portfolio (served from the same origin as the page)
=============================================================================

The page tries these files first so OCR works even where requests to other
hosts are blocked (e.g., inside app webviews). If they are missing (for
example, when index.html is opened on its own), the page falls back to
jsDelivr and then unpkg.

Files and sources (downloaded 2026-12-24):

- tesseract.min.js
  tesseract.js v5.1.1, https://cdn.jsdelivr.net/npm/tesseract.js@5.1.1/dist/tesseract.min.js
  License: MIT
- worker.min.js
  tesseract.js v5.1.1, https://cdn.jsdelivr.net/npm/tesseract.js@5.1.1/dist/worker.min.js
  License: MIT
- tesseract-core-simd-lstm.wasm.js
  tesseract.js-core v5.1.1, https://cdn.jsdelivr.net/npm/tesseract.js-core@5.1.1/tesseract-core-simd-lstm.wasm.js
  License: Apache-2.0
- tesseract-core-lstm.wasm.js
  tesseract.js-core v5.1.1, https://cdn.jsdelivr.net/npm/tesseract.js-core@5.1.1/tesseract-core-lstm.wasm.js
  (non-SIMD fallback for older WebViews)
  License: Apache-2.0
- kor.traineddata.gz
  @tesseract.js-data/kor 4.0.0_best_int,
  https://cdn.jsdelivr.net/npm/@tesseract.js-data/kor/4.0.0_best_int/kor.traineddata.gz
  License: Apache-2.0 (tessdata)
- eng.traineddata.gz
  @tesseract.js-data/eng 4.0.0_best_int,
  https://cdn.jsdelivr.net/npm/@tesseract.js-data/eng/4.0.0_best_int/eng.traineddata.gz
  License: Apache-2.0 (tessdata)

The page passes workerPath / corePath / langPath to Tesseract.createWorker
so the worker, WASM core and language data are all fetched from this
folder (same origin) before any CDN is tried.
