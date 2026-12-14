# ClearWayAI technical documentation portal

Cổng tài liệu mở bằng tiếng Việt. Dùng Ctrl+K để tìm hướng dẫn có dấu hoặc không dấu, chuyển sang English guide hoặc xem ảnh chụp bản phát lại. [Hướng dẫn V2](../docs/v2/overview.md)

Kiểm tra từ gốc dự án trong môi trường phát triển đã cài phụ thuộc.

```bash
python -m pytest -o addopts= -q --import-mode=importlib tests/test_v2_release_docs.py
```

The existing React, Vite and TypeScript portal opens 14 V2 guides starting with the Vietnamese overview before the 24 historical MVP chapters. The V2 text comes directly from [docs/v2](../docs/v2/operations.md) through Vite raw imports. The site labels local demonstrations, the release proposal and historical chapters separately. The [V2 matrix](../docs/v2/COMPLETION_MATRIX.md) is the verification record.

## Local development

After `pnpm install --frozen-lockfile` from the repository root, run `npm --prefix docs-site run dev`. Open [the portal](http://localhost:3001/ClearWayAI/). Search with Ctrl+K or Cmd+K, open an API entry and try the browser back button. Hash links such as #v2-demo work under the configured Pages base path.

```bash
npm --prefix docs-site run build
node docs-site/tests/check-build.mjs
npm --prefix docs-site run preview
```

The asset check reads the actual Vite output, checks styles and verifies the guide titles, IDs and bundled screenshots. The [Pages workflow](../.github/workflows/docs-deploy.yml) runs on matching pushes to main and manual dispatch. A local build does not publish the site. Review the [release checklist](../docs/v2/release.md) before merging.

For an optional browser check, install Chrome and make Playwright available to Node. Run `node docs-site/tests/portal.mjs` after the build. It starts a temporary loopback preview, checks navigation, API rows, search, browser history and all V2 articles at 390 px, then shuts down. Set `DOCS_SHOT` to a PNG path to capture the start page.
