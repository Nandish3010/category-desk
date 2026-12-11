# Static site: the build happens before docker (see deploy.sh). Only dist/ and nginx.conf are needed.
FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY dist/ /usr/share/nginx/html/
EXPOSE 8080
