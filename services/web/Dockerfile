# Build context: the services/ folder:
#   az acr build -r <acr> -t uc3/web:<tag> -f services/web/Dockerfile services
# Phase 3 placeholder page; Phase 5 replaces it with the React app (same image name and port).
FROM nginxinc/nginx-unprivileged:1.27-alpine
COPY web/templates/default.conf.template /etc/nginx/templates/default.conf.template
COPY web/site/ /usr/share/nginx/html/
EXPOSE 8080
