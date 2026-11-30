# Three targets from one base:
#   dev   (compose's dev-web): dependencies installed, source bind-mounted; runs the tests and the type check
#   build: type-check and build the static app
#   prod  (the default; compose's frontend-app): nginx serves the build and proxies /api to api-service
FROM node:22-alpine AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

FROM deps AS dev
COPY . .
CMD ["npm", "test", "--", "--run"]

FROM deps AS build
COPY . .
# Empty: the app calls /api on its own origin, which nginx proxies. Set it to call an API elsewhere.
ARG VITE_API_URL=
ENV VITE_API_URL=$VITE_API_URL
RUN npm run build

FROM nginx:1.27-alpine AS prod
# The image's entrypoint renders templates/*.template into conf.d/ at start; NGINX_ENTRYPOINT_LOCAL_RESOLVERS=1 fills
# NGINX_LOCAL_RESOLVERS from /etc/resolv.conf (nginx.conf.template)
ENV NGINX_ENTRYPOINT_LOCAL_RESOLVERS=1 \
    API_UPSTREAM=api-service:8000
COPY nginx.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD wget -qO- http://127.0.0.1/healthz || exit 1
