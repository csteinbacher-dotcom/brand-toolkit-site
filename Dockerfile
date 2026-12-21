# RapidSOS brand toolkit: static site served by nginx (non-root, listens on PORT, default 8080).
FROM nginxinc/nginx-unprivileged:1.27-alpine

ENV PORT=8080
# Site source. Internal links are NOT in this repo: index.html holds ${LINK_...} placeholders,
# filled from the service's environment variables when the container starts (see docker/40-render-links.sh).
COPY index.html /usr/share/nginx/site-src/index.html
COPY images/ /usr/share/nginx/site-src/images/
COPY nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY docker/40-render-links.sh /docker-entrypoint.d/40-render-links.sh

USER root
RUN chmod 755 /docker-entrypoint.d/40-render-links.sh
USER 101

EXPOSE 8080
