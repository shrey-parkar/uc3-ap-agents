# Build context: the services/ folder:
#   az acr build -r <acr> -t uc3/web:<tag> -f services/web/Dockerfile services
# Stage 1 builds the React app; stage 2 serves it with nginx and passes /api/ to ap-api.

FROM node:22-alpine AS build
WORKDIR /src
COPY web/app/package.json web/app/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/app/ ./
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.27-alpine
COPY web/templates/default.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /src/dist/ /usr/share/nginx/html/
EXPOSE 8080
