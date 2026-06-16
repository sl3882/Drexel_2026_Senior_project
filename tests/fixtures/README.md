# Test Fixtures

`local_smoke.html` is a synthetic minimal fixture for fast CLI smoke coverage.

`sec/tm2518323d10_ex99-2.htm` is a real EDGAR exhibit downloaded from:

https://www.sec.gov/Archives/edgar/data/868675/000110465925063652/tm2518323d10_ex99-2.htm

Additional real EDGAR fixtures for local development:

- `sec/rbiseptember2024-indentu.htm`
  https://www.sec.gov/Archives/edgar/data/1618755/000161875524000067/rbiseptember2024-indentu.htm
- `sec/e24007_ex4-3.htm`
  https://www.sec.gov/Archives/edgar/data/78128/000155278124000010/e24007_ex4-3.htm
- `sec/ex_421450.htm`
  https://www.sec.gov/Archives/edgar/data/100885/000143774922022126/ex_421450.htm

Keep external fixtures checked in and immutable so tests do not depend on network access.
