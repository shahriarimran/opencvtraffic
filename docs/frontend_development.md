# Frontend development

Requirements: current Node.js and npm.

```powershell
cd apps/web
npm install
npm run generate:api
npm run typecheck
npm run lint
npm run format:check
npm run test
npm run build
npx playwright install chromium
npm run test:e2e
```

Vite proxies `/api` to the local development API. TanStack Query owns server
cache, Zustand owns small workspace UI state, and React-Konva owns the camera
canvas. No traffic or signal formula belongs in TypeScript. After mutations,
queries are invalidated and canonical backend records are fetched again.

Vitest/Testing Library cover components, Playwright covers the manual and video
critical paths, and strict TypeScript plus ESLint are release gates.

Runtime packages are React/React DOM, React Router, TanStack Query, Zustand,
Konva, and React-Konva. Development packages are TypeScript, Vite and its React
plugin, ESLint and TypeScript/React rules, Prettier, Vitest, jsdom, Testing
Library, Playwright, Node/React type declarations, and openapi-typescript.
# Workbench development notes

Commands live under `apps/web/src/workbench/commands`. Add behavior there before
exposing it through another menu or toolbar. Zustand stores transient UI state;
React Query and the API remain authoritative for project and result state.
Panel layout persistence is session-scoped. Run typecheck, lint, Prettier,
Vitest, the production build, and Playwright after workbench changes.
