# Reference Data and Asset Policy

This file is a practical project rule, not legal advice. Review the applicable terms before any public distribution or commercial use.

## F1 reference data

- FastF1 (https://github.com/theOehrly/Fast-F1) is a third-party Python package for accessing F1 timing, telemetry, position, tyre, weather, and results data. Its software licence does not grant rights to the underlying F1 data.
- Formula 1 guidelines (https://www.formula1.com/en/information/guidelines.4EOKE9RRqevL4niTK9kWyt) state that timing/results data is protected by copyright and database rights, and restrict substantial reproduction and commercial use.
- Do not assume public visibility means permission to scrape, redistribute, bundle, or commercially use the data.
- Do not ship external F1 datasets in the default build. Keep any permitted local reference data distinct from simulator-generated sessions and record provenance and rights-review status.
- Use independently generated simulator telemetry for demos by default.

## Game assets and inspiration

- Do not rip or reuse protected assets from Real Car Racing or another commercial game.
- Build original car/track designs, UI, branding, and presentation, or use assets whose licences clearly permit the intended use and redistribution.
- Track creator, source, licence, attribution requirements, modification permissions, and redistribution permissions for each third-party asset.
- Do not imply official Formula 1, FIA, team, or driver affiliation. Seek permission for protected marks, liveries, or likenesses where needed.

## Android visual-quality policy

- Visual quality is judged by art direction, materials, lighting, motion, audio, controls, and stable frame pacing—not by the download size.
- Profile on real target devices. Use scalable quality settings, LODs, texture compression, and optional packs only where they measurably help.
- The MVP should deliver one polished original car and one polished original circuit before expanding scope.
