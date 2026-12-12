FROM node:24-alpine AS dev
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY index.html tsconfig.json vite.config.ts ./
COPY src ./src
CMD ["npm", "start"]

FROM dev AS build
RUN npm run build

FROM nginx:1.28-alpine
COPY nginx.conf /etc/nginx/nginx.conf.template
COPY --from=build /app/dist/ /usr/share/nginx/html/
COPY src/fonts/OFL.txt /usr/share/nginx/html/src/fonts/OFL.txt
USER 65532:65532
ENTRYPOINT ["/bin/sh", "-ec", "envsubst '$PORT $API_ADDRESS' < /etc/nginx/nginx.conf.template > /tmp/nginx.conf && exec nginx -c /tmp/nginx.conf -g 'daemon off;'"]
