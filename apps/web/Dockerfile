FROM node:20-alpine AS builder

WORKDIR /app

COPY package.json pnpm-workspace.yaml* ./
COPY packages/shared/package.json ./packages/shared/
COPY apps/web/package.json ./apps/web/

RUN npm install -g pnpm && pnpm install --frozen-lockfile || npm install

COPY packages/shared ./packages/shared
COPY apps/web ./apps/web
COPY simulation/experiments/inflow_gate_results.json ./simulation/experiments/
COPY simulation/experiments/rolling_gate_drain_results.json ./simulation/experiments/
COPY simulation/experiments/diversion_results.json ./simulation/experiments/

RUN npm --prefix packages/shared run build || true
RUN npm --prefix apps/web run build

FROM nginx:alpine
COPY --from=builder /app/apps/web/dist /usr/share/nginx/html
COPY apps/web/nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 3000
CMD ["nginx", "-g", "daemon off;"]

