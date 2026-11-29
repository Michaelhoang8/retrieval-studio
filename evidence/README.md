# Evidence index

- [independent-reconciliation.json](independent-reconciliation.json): executed publisher/selection reconstruction, train pairs/scales/objectives, all held-out rankings and intervals; no application imports.
- [independent-review.json](independent-review.json): separate reviewer's metric/ranking/interval calculations with explicit scope and hashes.
- [validation.json](validation.json): executed checks and browser/CI status.
- [browser-export-verification.json](browser-export-verification.json): independent full-corpus ranking/citation verification of actual downloaded JSON.
- reproduction.json: retained disposable full-build comparison; timings excluded from equality checks.
- [screenshots.json](screenshots.json) and [browser-review.json](browser-review.json): nine actual CUA viewport captures and completed observations, including mobile source reading and corrected legacy success/error states.

Hosted Chromium screenshots, downloads and an actual recording are uploaded as the actual-browser-evidence workflow artifact. Authored scripts are not counted as executed before CI runs. Controlled HTML/delay fixtures never alter publisher corpus or research results.
